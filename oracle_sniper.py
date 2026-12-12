#!/usr/bin/env python3
"""
Oracle Always Free A1 auto-retry — Asentum validator (Aa / d71an).

Tujuan: merebut slot VM.Standard.A1.Flex 2 OCPU / 8 GB di
ap-singapore-1 (AD-1) begitu Oracle punya kapasitas kosong.
Jalan di GitHub Actions tiap 15 menit, tanpa PC/HP menyala.

Cara pakai: baca README.md di folder yang sama.
JANGAN pernah menaruh private key / OCID asli di file ini —
semuanya dibaca dari environment / GitHub Secrets.

Exit code:
  0 = instance sudah ada / baru berhasil dibuat dan RUNNING
  1 = kapasitas masih penuh di run ini (workflow akan coba lagi
      di jadwal berikutnya — ini normal, bukan error)
  2 = konfigurasi / autentikasi salah — BERHENTI, perbaiki dulu,
      jangan dipaksa retry
"""

import os
import re
import sys
import time

import oci
from oci.exceptions import ServiceError


def env(name, default=""):
    value = os.environ.get(name, default).strip()
    return value


def pick(pattern, value):
    """Ambil potongan yang cocok dari tempelan secret.

    Secret diisi manual dari HP, jadi tempelannya bisa ikut membawa
    label (mis. 'fingerprint=...'), spasi, atau seluruh config file.
    Script yang menyesuaikan, bukan Aa yang harus menempel sempurna.
    """
    m = re.search(pattern, value or "", re.IGNORECASE | re.DOTALL)
    return m.group(0).strip() if m else (value or "").strip()


def log(msg):
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}] {msg}", flush=True)


def main():
    tenancy = env("OCI_TENANCY_OCID")
    user = env("OCI_USER_OCID")
    fingerprint = env("OCI_FINGERPRINT")
    private_key = env("OCI_PRIVATE_KEY")
    region = env("OCI_REGION", "ap-singapore-1")
    compartment = env("OCI_COMPARTMENT_OCID")
    subnet = env("OCI_SUBNET_OCID")
    ssh_key = env("OCI_SSH_PUBLIC_KEY")
    image_id = env("OCI_IMAGE_ID")  # boleh kosong -> dicari otomatis
    instance_name = env("OCI_INSTANCE_NAME", "asentum-validator-auto")

    # Normalisasi tempelan secret (lihat pick() di atas).
    tenancy = pick(r"ocid1\.tenancy\.oc1\.\.[a-z0-9]+", tenancy)
    user = pick(r"ocid1\.user\.oc1\.\.[a-z0-9]+", user)
    fingerprint = pick(r"(?:[0-9a-f]{2}:){15}[0-9a-f]{2}", fingerprint).lower()
    compartment = pick(r"ocid1\.(?:tenancy|compartment)\.oc1\.\.[a-z0-9]+", compartment)
    subnet = pick(r"ocid1\.subnet\.oc1\.[a-z0-9-]*\.[a-z0-9]+", subnet)
    private_key = pick(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
        private_key)
    ssh_key = pick(
        r"(?:ssh-rsa|ssh-ed25519|ecdsa-sha2-nistp\d+)\s+[A-Za-z0-9+/=]+",
        ssh_key)

    missing = [n for n, v in [
        ("OCI_TENANCY_OCID", tenancy),
        ("OCI_USER_OCID", user),
        ("OCI_FINGERPRINT", fingerprint),
        ("OCI_PRIVATE_KEY", private_key),
        ("OCI_COMPARTMENT_OCID", compartment),
        ("OCI_SUBNET_OCID", subnet),
        ("OCI_SSH_PUBLIC_KEY", ssh_key),
    ] if not v]
    if missing:
        log(f"CONFIG SALAH — secret ini belum diisi: {', '.join(missing)}")
        return 2

    # Cek format tanpa mencetak isi secret: kalau masih salah, log
    # menyebut nama secret-nya saja supaya sekali baca langsung tahu
    # mana yang harus diperbaiki, tanpa bolak-balik screenshot.
    bad_format = [n for n, v, pat in [
        ("OCI_TENANCY_OCID", tenancy, r"ocid1\.tenancy\.oc1\.\.[a-z0-9]+$"),
        ("OCI_USER_OCID", user, r"ocid1\.user\.oc1\.\.[a-z0-9]+$"),
        ("OCI_FINGERPRINT", fingerprint, r"(?:[0-9a-f]{2}:){15}[0-9a-f]{2}$"),
        ("OCI_PRIVATE_KEY", private_key,
         r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*-----END [A-Z ]*PRIVATE KEY-----$"),
        ("OCI_COMPARTMENT_OCID", compartment,
         r"ocid1\.(?:tenancy|compartment)\.oc1\.\.[a-z0-9]+$"),
        ("OCI_SUBNET_OCID", subnet, r"ocid1\.subnet\.oc1\.[a-z0-9-]*\.[a-z0-9]+$"),
        ("OCI_SSH_PUBLIC_KEY", ssh_key,
         r"(?:ssh-rsa|ssh-ed25519|ecdsa-sha2-nistp\d+)\s+[A-Za-z0-9+/=]+$"),
    ] if not re.fullmatch(pat, v, re.IGNORECASE | re.DOTALL)]
    if bad_format:
        log("CONFIG SALAH — format secret ini tidak dikenali: "
            f"{', '.join(bad_format)}. Perbaiki secret itu saja.")
        return 2

    config = {
        "user": user,
        "fingerprint": fingerprint,
        "tenancy": tenancy,
        "region": region,
        "key_content": private_key,
    }
    try:
        # Jangan bangun Signer manual: SDK versi baru mewajibkan
        # private_key_file_location. Config dict dengan key_content
        # sudah cukup, SDK yang membangun signer-nya sendiri.
        oci.config.validate_config(config)
        compute = oci.core.ComputeClient(config)
        identity = oci.identity.IdentityClient(config)
        network = oci.core.VirtualNetworkClient(config)
    except Exception as e:  # noqa: BLE001 - kunci salah format, dsb.
        log(f"CONFIG SALAH — tidak bisa membangun signer/OCI client: {e}")
        return 2

    # 1) Cek dulu: instance dengan nama ini sudah ada? Jangan bikin dobel.
    try:
        existing = compute.list_instances(
            compartment_id=compartment, display_name=instance_name
        ).data
    except ServiceError as e:
        log(f"GAGAL cek instance lama: {e.status} {e.code} {e.message}")
        return 2 if e.status in (401, 403, 404) else 1
    for inst in existing:
        if inst.lifecycle_state not in ("TERMINATED", "TERMINATING"):
            log(f"Instance '{instance_name}' SUDAH ADA: {inst.id} "
                f"({inst.lifecycle_state}). Berhenti, tidak bikin dobel.")
            return 0

    # 2) Availability domain: Singapore cuma punya AD-1.
    try:
        ads = identity.list_availability_domains(compartment_id=compartment).data
        ad = ads[0].name
        log(f"Availability domain: {ad}")
    except ServiceError as e:
        log(f"GAGAL baca availability domain: {e.status} {e.code} {e.message}")
        return 2 if e.status in (401, 403) else 1

    # 3) Image: kalau tidak diisi, cari Ubuntu 22.04 Minimal aarch64 terbaru.
    if not image_id:
        try:
            images = compute.list_images(
                compartment_id=compartment,
                operating_system="Canonical Ubuntu",
                shape="VM.Standard.A1.Flex",
                sort_by="TIMECREATED", sort_order="DESC",
            ).data
            # Nama image tidak selalu mengandung kata "Minimal" untuk
            # aarch64, jadi saring bertahap: 22.04 + Minimal dulu,
            # lalu 22.04 aarch64 apa pun. Nama image bukan secret,
            # aman dicetak ke log untuk diagnosis.
            names = [i.display_name or "" for i in images]
            log(f"Image Ubuntu untuk A1.Flex yang tersedia: {names[:10]}")
            picked = [i for i in images
                      if "22.04" in (i.display_name or "")
                      and "Minimal" in (i.display_name or "")]
            if not picked:
                picked = [i for i in images
                          if "22.04" in (i.display_name or "")
                          and "aarch64" in (i.display_name or "")]
            if not picked:
                log("CONFIG SALAH — image Ubuntu 22.04 aarch64 tidak ketemu. "
                    "Isi OCI_IMAGE_ID manual dari console.")
                return 2
            images = picked
            image_id = images[0].id
            log(f"Image otomatis: {images[0].display_name}")
        except ServiceError as e:
            log(f"GAGAL cari image: {e.status} {e.code} {e.message}")
            return 2 if e.status in (401, 403) else 1

    # 4) Loop retry di dalam satu run. Sengaja TIDAK isi fault_domain:
    #    Oracle boleh menaruh instance di fault domain mana pun yang
    #    masih punya slot di AD-1 (saran resmi Oracle untuk error ini).
    details = oci.core.models.LaunchInstanceDetails(
        compartment_id=compartment,
        availability_domain=ad,
        display_name=instance_name,
        shape="VM.Standard.A1.Flex",
        shape_config=oci.core.models.LaunchInstanceShapeConfigDetails(
            ocpus=2.0, memory_in_gbs=8.0,
        ),
        source_details=oci.core.models.InstanceSourceViaImageDetails(
            image_id=image_id, boot_volume_size_in_gbs=50,
        ),
        create_vnic_details=oci.core.models.CreateVnicDetails(
            subnet_id=subnet, assign_public_ip=True,
        ),
        metadata={"ssh_authorized_keys": ssh_key},
    )

    max_attempts = int(env("MAX_ATTEMPTS_PER_RUN", "12"))
    for attempt in range(1, max_attempts + 1):
        log(f"Percobaan {attempt}/{max_attempts}: LaunchInstance 2 OCPU / 8 GB ...")
        try:
            launched = compute.launch_instance(details).data
            log(f"DAPAT SLOT! Instance {launched.id} ({launched.lifecycle_state})")
            break
        except ServiceError as e:
            msg = str(e.message or "")
            # Kapasitas penuh: ini yang diharapkan. Tunggu, coba lagi.
            if e.status == 500 and "Out of host capacity" in msg:
                log("Masih Out of host capacity. Tunggu 60 detik, coba lagi.")
                if attempt == max_attempts:
                    log("Run ini habis. Jadwal berikutnya (15 menit lagi) coba lagi.")
                    return 1
                time.sleep(60)
                continue
            # Rate limit: jangan ngegas, tunggu 3x lebih lama.
            if e.status == 429 or "TooManyRequests" in str(e.code):
                log("Kena 429 Too Many Requests. Tunggu 180 detik.")
                if attempt == max_attempts:
                    return 1
                time.sleep(180)
                continue
            # Error lain (400/401/403/dll) = konfigurasi salah. BERHENTI.
            log(f"BERHENTI — bukan soal kapasitas: {e.status} {e.code} {msg}")
            return 2
        except Exception as e:  # noqa: BLE001 - jaringan dsb.
            log(f"Error tak terduga: {e}. Tunggu 60 detik.")
            if attempt == max_attempts:
                return 1
            time.sleep(60)

    # 5) Tunggu sampai RUNNING, lalu ambil IP publiknya.
    log("Menunggu instance RUNNING (maks ~10 menit) ...")
    for _ in range(40):
        inst = compute.get_instance(launched.id).data
        if inst.lifecycle_state == "RUNNING":
            log("Instance RUNNING.")
            break
        if inst.lifecycle_state in ("TERMINATED", "TERMINATING"):
            log(f"Instance gagal: {inst.lifecycle_state}. Cek console.")
            return 2
        time.sleep(15)
    else:
        log("Instance belum RUNNING setelah ~10 menit. Cek console manual.")
        return 0

    try:
        attachments = compute.list_vnic_attachments(
            compartment_id=compartment, instance_id=launched.id).data
        for att in attachments:
            vnic = network.get_vnic(att.vnic_id).data
            if vnic.public_ip:
                log(f"IP PUBLIK: {vnic.public_ip}")
                print(f"PUBLIC_IP={vnic.public_ip}", flush=True)
    except Exception as e:  # noqa: BLE001
        log(f"Tidak bisa baca IP publik otomatis ({e}) — lihat di console.")

    log("SELESAI. Matikan workflow ini di GitHub (Actions > Oracle A1 Auto Retry "
        "> Disable workflow) supaya tidak jalan lagi.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
