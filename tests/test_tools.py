from app.tools import ToolRunner

A, B = "+21655000001", "+21655000002"


def runner(db, clock, phone=A):
    return ToolRunner(db, phone, clock)


def named(db, clock, phone=A, name="Hadil"):
    r = runner(db, clock, phone)
    assert r.run("save_contact", {"name": name})["ok"]
    return r


def test_slots_weekday_and_weekend(db, clock):
    r = runner(db, clock)
    res = r.run("check_availability", {"date": "2026-12-08"})  # mardi
    assert res["slots"][0] == "09:00" and res["total_free"] == 16
    assert r.run("check_availability", {"date": "2026-12-12"})["slots"] == []  # samedi


def test_past_and_invalid_dates(db, clock):
    r = runner(db, clock)
    assert "passée" in r.run("check_availability", {"date": "2026-12-01"})["error"]
    assert "invalide" in r.run("check_availability", {"date": "demain"})["error"]


def test_today_hides_past_slots(db, clock):  # il est 10:00 : premier créneau > 10:30
    slots = runner(db, clock).run("check_availability", {"date": "2026-12-07"})["total_free"]
    assert slots == 12  # 11:00 ... 16:30


def test_booking_needs_name(db, clock):
    res = runner(db, clock).run("book_appointment", {"date": "2026-12-08", "time": "10:00"})
    assert "save_contact" in res["error"]


def test_book_then_slot_taken_for_others(db, clock):
    a, b = named(db, clock, A), named(db, clock, B, "Sami")
    assert a.run("book_appointment", {"date": "2026-12-08", "time": "10:00"})["ok"]
    assert "disponible" in b.run("book_appointment", {"date": "2026-12-08", "time": "10:00"})["error"]
    assert "10:00" not in b.run("check_availability", {"date": "2026-12-08"})["slots"]


def test_off_grid_time_rejected(db, clock):
    assert "error" in named(db, clock).run("book_appointment", {"date": "2026-12-08", "time": "10:15"})


def test_max_two_upcoming(db, clock):
    a = named(db, clock)
    assert a.run("book_appointment", {"date": "2026-12-08", "time": "09:00"})["ok"]
    assert a.run("book_appointment", {"date": "2026-12-08", "time": "09:30"})["ok"]
    assert "Limite" in a.run("book_appointment", {"date": "2026-12-08", "time": "10:00"})["error"]


def test_cannot_cancel_someone_elses_appointment(db, clock):
    a, b = named(db, clock, A), named(db, clock, B, "Sami")
    appt = a.run("book_appointment", {"date": "2026-12-08", "time": "10:00"})["appointment_id"]
    assert "introuvable" in b.run("cancel_appointment", {"appointment_id": appt})["error"]
    assert a.run("cancel_appointment", {"appointment_id": appt})["ok"]
    assert "10:00" in a.run("check_availability", {"date": "2026-12-08"})["slots"]  # créneau libéré


def test_list_only_own(db, clock):
    a, b = named(db, clock, A), named(db, clock, B, "Sami")
    a.run("book_appointment", {"date": "2026-12-08", "time": "10:00"})
    assert len(a.run("list_my_appointments", {})["appointments"]) == 1
    assert b.run("list_my_appointments", {})["appointments"] == []


def test_validation_and_unknown_tool(db, clock):
    r = runner(db, clock)
    assert "error" in r.run("save_contact", {"name": "x"})
    assert "error" in r.run("save_contact", {"name": "Hadil", "email": "pas-un-mail"})
    assert "error" in r.run("check_availability", {})          # argument manquant fourni par le modèle
    assert "error" in r.run("delete_everything", {})
    assert "error" in r.run("list_my_appointments", {"phone": "+21699999999"})  # aucun outil n'accepte un téléphone


def test_escalation_flag(db, clock):
    r = runner(db, clock)
    r.run("escalate_to_human", {"reason": "client furieux"})
    assert r.escalated and db.one("SELECT status FROM conversations WHERE phone=?", (A,))["status"] == "human"
