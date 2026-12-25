"""Manage training patient profiles and return appointment history for one profile."""

import hashlib
import hmac
import re
import secrets
import time

from data.appointment_database import DB_PATH, connection, transaction

ACCESS_LIFETIME = 900
_ACCESS_KEY = secrets.token_bytes(32)
GENDERS = {"lelaki", "perempuan", "tidak_dinyatakan"}


class ProfileError(ValueError):
    pass


def patient_label(alias):
    return "Pesakit " + alias.removeprefix("Pesakit Demo ") if alias.startswith("Pesakit Demo ") else alias


def contains_ic(value):
    if not isinstance(value, str):
        return False
    if re.fullmatch(r"[A-Z][A-Z0-9-]{2,15}-[0-9]{8}-[0-9]{4}", value.strip()):
        return False
    return bool(re.search(r"(?<![0-9])(?:[0-9]{6}-[0-9]{2}-[0-9]{4}|[0-9]{6} [0-9]{2} [0-9]{4}|[0-9]{12})(?![0-9])", value))


def ic_digest(value):
    if not isinstance(value, str) or not re.fullmatch(r"000000-?00-?[0-9]{4}", value.strip()):
        raise ProfileError("Gunakan IC latihan dalam format 000000-00-0001. Jangan masukkan IC sebenar.")
    return hashlib.sha256(value.strip().replace("-", "").encode("ascii")).hexdigest()


def initialise_profiles(conn, demo_patients):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS patient_profiles(
            patient_id TEXT PRIMARY KEY REFERENCES patients(patient_id),
            ic_digest TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            age INTEGER,
            gender TEXT
        )
    """)
    conn.executemany("INSERT OR IGNORE INTO patient_profiles VALUES (?, ?, ?, NULL, NULL)", [
        (pid, ic_digest(f"000000-00-{i:04d}"), f"Pesakit {i:02d}")
        for i, pid in enumerate(demo_patients, 1)
    ])


def issue_access(patient_id):
    payload = f"{patient_id}.{int(time.time()) + ACCESS_LIFETIME}"
    signature = hmac.digest(_ACCESS_KEY, payload.encode("ascii"), "sha256").hex()
    return f"{payload}.{signature}"


def verified_patient(token):
    if isinstance(token, str):
        parsed = re.fullmatch(r"(P[0-9]{3}|PT-[A-F0-9]{12})[.]([0-9]{1,12})[.]([a-f0-9]{64})", token)
        if parsed:
            pid, expires, signature = parsed.groups()
            expected = hmac.digest(_ACCESS_KEY, f"{pid}.{expires}".encode("ascii"), "sha256").hex()
            if int(expires) > time.time() and hmac.compare_digest(signature, expected):
                return pid
    raise ProfileError("Semakan profil tamat atau tidak sah. Sila semak profil semula.")


def profile_fields(body):
    name, age, gender = body.get("name"), body.get("age"), body.get("gender")
    if not isinstance(name, str) or not 2 <= len(name.strip()) <= 100 or not any(c.isalpha() for c in name) or any(c.isdecimal() or not c.isprintable() for c in name):
        raise ProfileError("Masukkan nama latihan yang sah.")
    if type(age) is not int or not 0 <= age <= 120 or not isinstance(gender, str) or gender not in GENDERS:
        raise ProfileError("Semak umur dan jantina.")
    return name.strip(), age, gender


def register_profile(conn, body, digest, existing):
    name, age, gender = profile_fields(body)
    if existing:
        if (existing["name"], existing["age"], existing["gender"]) == (name, age, gender):
            return existing
        raise ProfileError("IC ini sudah berdaftar. Gunakan empat digit terakhir di kaunter digital untuk semak profil.")
    pid = "PT-" + secrets.token_hex(6).upper()
    conn.execute("INSERT INTO patients VALUES (?, ?, ?)", (pid, f"Pesakit {pid}", ""))
    conn.execute("INSERT INTO patient_profiles VALUES (?, ?, ?, ?, ?)", (pid, digest, name, age, gender))
    return {"patient_id": pid, "name": name, "age": age, "gender": gender}


def appointment_history(conn, patient_id):
    rows = conn.execute("""
        SELECT s.slot_date, s.slot_time, a.appointment_type, a.status
        FROM appointments a JOIN slots s ON a.slot_id = s.slot_id
        WHERE a.patient_id = ?
        ORDER BY s.slot_date DESC, s.slot_time DESC LIMIT 5
    """, (patient_id,))
    return [dict(row) for row in rows]


def check_profile(body, path=DB_PATH, *, include_history=True):
    operation = body.get("operation")
    if operation == "lookup_last_four":
        digits = body.get("last_four")
        if not isinstance(digits, str) or not re.fullmatch(r"[0-9]{4}", digits):
            raise ProfileError("Masukkan empat digit terakhir IC latihan sahaja.")
        # Every training IC has the same prefix. The unique digest already
        # identifies the full training number without an additional field.
        digest = ic_digest("00000000" + digits)
    elif operation in ("register", "lookup", "edit_details", "update_details"):
        digest = ic_digest(body.get("ic"))
    else:
        raise ProfileError("Pilih sama ada anda pernah berdaftar.")
    with connection(path) as conn, transaction(conn):
        profile = conn.execute("SELECT * FROM patient_profiles WHERE ic_digest = ?", (digest,)).fetchone()
        if operation == "register":
            profile = register_profile(conn, body, digest, profile)
        if profile is None:
            raise ProfileError("Tiada profil yang sepadan. Semak empat digit terakhir atau daftar di laman web VisKlinik.")
        if operation in ("edit_details", "update_details"):
            if operation == "edit_details":
                return {field: profile[field] for field in ("name", "age", "gender")}
            name, age, gender = profile_fields(body)
            conn.execute("UPDATE patient_profiles SET name = ?, age = ?, gender = ? WHERE patient_id = ?",
                         (name, age, gender, profile["patient_id"]))
            return {"name": name, "age": age, "gender": gender}
        history = appointment_history(conn, profile["patient_id"]) if include_history else []
    return {"name": profile["name"], "patient_access": issue_access(profile["patient_id"]), "history": history}


def appointments_by_last_four(last_four, path=DB_PATH, *, active_only=False):
    digits = last_four.strip() if isinstance(last_four, str) else ""
    if not re.fullmatch(r"[0-9]{4}", digits):
        raise ProfileError("Masukkan empat digit terakhir IC latihan sahaja, contohnya 1234.")
    digest = ic_digest("00000000" + digits)
    with connection(path) as conn:
        profile = conn.execute(
            "SELECT patient_id, name FROM patient_profiles WHERE ic_digest = ?",
            (digest,),
        ).fetchone()
        if profile is None:
            raise ProfileError("Tiada profil yang sepadan dengan 4 digit terakhir IC latihan tersebut.")
        rows = [dict(row) for row in conn.execute("""
            SELECT a.*, p.alias AS patient_alias, p.contact_number,
                   s.specialist_id, s.slot_date, s.slot_time,
                   d.name AS specialist_name, d.specialty
            FROM appointments a
            JOIN patients p ON p.patient_id = a.patient_id
            JOIN slots s ON s.slot_id = a.slot_id
            JOIN specialists d ON d.specialist_id = s.specialist_id
            WHERE a.patient_id = ?
            ORDER BY CASE WHEN a.status = 'confirmed' THEN 0 ELSE 1 END,
                     s.slot_date ASC, s.slot_time ASC
        """, (profile["patient_id"],))]
    if active_only:
        rows = [row for row in rows if row["status"] == "confirmed"]
    for row in rows:
        row["profile_name"] = profile["name"]
    return {"patient_id": profile["patient_id"], "name": profile["name"], "appointments": rows}
