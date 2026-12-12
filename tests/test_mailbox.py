"""Connected-mailbox tests: Settings > Job-alert emails, Check email now, and
the daily digest. A fake IMAP server and an in-memory credential store stand
in for the real ones, so nothing here touches a real inbox or keychain.
Run: python tests/test_mailbox.py
"""

import imaplib
import os
import tempfile
from pathlib import Path

import keyring
import keyring.backend
import keyring.errors

from support import FIXTURES, check, main  # noqa: E402 - also puts the repo on sys.path
from jobagent import cli, mailbox, webapp  # noqa: E402
from jobagent.db import Database  # noqa: E402

CONFIG = {"titles": {"include": ["analyst", "manager"], "exclude": []},
          "keywords": {"boost": {}, "block": []}, "companies": {"exclude": []},
          "locations": {"unknown_ok": True}, "min_score": 0}
ALERT = (FIXTURES / "alerts" / "linkedin.eml").read_bytes()
NEWSLETTER = b"From: news@indeed.com\r\nSubject: Career tips\r\n\r\nFive tips for your interview."
PASSWORD = "abcd efgh ijkl mnop"


class MemoryKeyring(keyring.backend.KeyringBackend):
    priority = 1

    def __init__(self):
        super().__init__()
        self.store = {}

    def get_password(self, service, user):
        return self.store.get((service, user))

    def set_password(self, service, user, password):
        self.store[(service, user)] = password

    def delete_password(self, service, user):
        if self.store.pop((service, user), None) is None:
            raise keyring.errors.PasswordDeleteError(user)


class FakeIMAP:
    """Just enough of imaplib.IMAP4_SSL: an inbox and a Trash folder."""
    password = "abcdefghijklmnop"
    servers: list = []

    def __init__(self, host, timeout=None):
        FakeIMAP.servers.append(self)
        self.host = host
        self.capabilities = ("IMAP4REV1", "MOVE")
        self.searches = []

    def login(self, user, password):
        if password != FakeIMAP.password:
            raise imaplib.IMAP4.error("[AUTHENTICATIONFAILED] Invalid credentials")
        return "OK", [b"logged in"]

    def select(self, mailbox, readonly=False):
        return "OK", [str(len(INBOX)).encode()]

    def list(self):
        return "OK", [b'(\\HasNoChildren) "/" "INBOX"',
                      b'(\\HasNoChildren \\Trash) "/" "[Gmail]/Trash"']

    def uid(self, command, *args):
        if command == "SEARCH":
            self.searches.append(args)
            return "OK", [b" ".join(INBOX)]
        if command == "FETCH":
            return "OK", [(b"1 (UID " + args[0] + b" BODY[] {9}", INBOX[args[0]]), b")"]
        if command == "MOVE":
            uid, folder = args
            TRASH[uid] = (folder, INBOX.pop(uid))
            return "OK", [b""]
        raise AssertionError(command)

    def logout(self):
        return "BYE", [b""]


INBOX: dict = {}
TRASH: dict = {}


def sandbox(fn):
    def run():
        real = (mailbox.SETTINGS_PATH, imaplib.IMAP4_SSL, keyring.get_keyring(),
                webapp.Database, webapp.cli.load_config)
        keyring.set_keyring(MemoryKeyring())
        imaplib.IMAP4_SSL = FakeIMAP
        INBOX.clear()
        TRASH.clear()
        FakeIMAP.servers.clear()
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            mailbox.SETTINGS_PATH = tmp / "mail.json"
            webapp.Database = lambda *a, **k: Database(tmp / "t.db")
            webapp.cli.load_config = lambda *a, **k: CONFIG
            try:
                fn(tmp, webapp.app.test_client())
            finally:
                (mailbox.SETTINGS_PATH, imaplib.IMAP4_SSL, ring, webapp.Database,
                 webapp.cli.load_config) = real
                keyring.set_keyring(ring)
    run.__name__ = fn.__name__
    return run


def connect(client, **extra):
    return client.put("/api/mail", json={"address": "someone@gmail.com", "password": PASSWORD, **extra})


@check
def address_checks_and_known_providers():
    assert mailbox.provider("a@gmail.com")[0] == "imap.gmail.com"
    assert mailbox.provider("a@example.org") == (None, None)
    for body, code in (({"address": "nope", "password": PASSWORD}, "bad_address"),
                       ({"address": "a@hotmail.com", "password": PASSWORD}, "microsoft"),
                       ({"address": "a@example.org", "password": PASSWORD}, "need_server"),
                       ({"address": "a@example.org", "server": "imap..x", "password": PASSWORD}, "bad_server"),
                       ({"address": "a@gmail.com", "password": "short"}, "bad_password")):
        try:
            mailbox.validate(body)
        except mailbox.MailError as e:
            assert e.code == code, (body, e.code)
        else:
            raise AssertionError(body)
    s = mailbox.validate({"address": " a@example.org ", "server": "IMAP.Example.org", "password": PASSWORD})
    assert s == {"address": "a@example.org", "server": "imap.example.org",
                 "password": "abcdefghijklmnop", "trash": True, "replies": False}, s


@check
def hostile_addresses_and_servers_are_rejected_quickly():
    import time
    start = time.perf_counter()
    for body in ({"address": "a@" + "!" * 100_000, "password": PASSWORD},
                 {"address": "a@example.org", "server": "0" + "0-" * 100_000, "password": PASSWORD},
                 {"address": "a@b." + "c" * 100_000, "password": PASSWORD}):
        try:
            mailbox.validate(body)
        except mailbox.MailError:
            pass
        else:
            raise AssertionError(body["address"][:20])
    assert time.perf_counter() - start < 1, time.perf_counter() - start
    assert mailbox._is_address("first.last+jobs@mail.example.co.uk")
    assert not mailbox._is_address("a b@example.org")
    assert not mailbox._is_address("a@@example.org")
    assert not mailbox._is_host("-imap.example.org")


@check
@sandbox
def connecting_signs_in_first_and_keeps_password_out_of_files(tmp, client):
    FakeIMAP.password = "abcdefghijklmnop"
    r = client.put("/api/mail", json={"address": "someone@gmail.com", "password": "wrong-password"})
    assert r.status_code == 400 and r.get_json()["code"] == "login_failed"
    assert not mailbox.SETTINGS_PATH.exists()

    r = connect(client)
    assert r.status_code == 200 and r.get_json()["connected"], r.get_json()
    assert FakeIMAP.servers[-1].host == "imap.gmail.com"
    assert "abcd" not in mailbox.SETTINGS_PATH.read_text(encoding="utf-8")
    assert "password" not in client.get("/api/mail").get_json()

    client.delete("/api/mail")
    assert client.get("/api/mail").get_json() == {"connected": False}
    assert keyring.get_password(mailbox.KEYRING_SERVICE, "someone@gmail.com") is None


@check
@sandbox
def check_adds_jobs_trashes_only_alerts_it_read(tmp, client):
    connect(client)
    INBOX.update({b"7": ALERT, b"8": NEWSLETTER})
    r = client.post("/api/mail/check").get_json()
    assert (r["emails"], r["imported"], r["added"], r["trashed"]) == (2, 1, 2, 1), r
    assert r["unrecognised"] == ["Career tips"], r
    assert TRASH == {b"7": ('"[Gmail]/Trash"', ALERT)}, TRASH
    assert list(INBOX) == [b"8"]  # the newsletter stays
    query = FakeIMAP.servers[-1].searches[-1]
    assert query[0] == "SINCE" and '"jobalerts-noreply@linkedin.com"' in query, query
    assert query.count("OR") == len(mailbox.SENDERS) - 1


@check
@sandbox
def keep_emails_option_leaves_inbox_alone(tmp, client):
    connect(client, trash=False)
    INBOX.update({b"7": ALERT})
    r = client.post("/api/mail/check").get_json()
    assert (r["added"], r["trashed"]) == (2, 0) and list(INBOX) == [b"7"], r
    assert client.post("/api/mail/check").get_json()["duplicates"] == 2


@check
@sandbox
def check_without_connection_or_with_revoked_password(tmp, client):
    r = client.post("/api/mail/check")
    assert r.status_code == 400 and r.get_json()["code"] == "not_set_up"
    connect(client)
    FakeIMAP.password = "revoked-in-account"
    try:
        r = client.post("/api/mail/check")
        assert r.status_code == 400 and r.get_json()["code"] == "login_failed"
    finally:
        FakeIMAP.password = "abcdefghijklmnop"


@check
@sandbox
def daily_digest_checks_connected_mailbox(tmp, client):
    import contextlib
    import io

    connect(client)
    INBOX.update({b"7": ALERT})
    real = cli.Database, cli.load_config, cli._run_ingest
    cli.Database = lambda *a, **k: Database(tmp / "t.db")
    cli.load_config = lambda *a, **k: CONFIG
    cli._run_ingest = lambda d, config: (0, 0, [], [])
    from jobagent import autotailor, db
    real_root, real_purge = db.ROOT, autotailor.purge_old
    db.ROOT, autotailor.purge_old = tmp, (lambda: 0)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            cli.main(["digest"])
    finally:
        cli.Database, cli.load_config, cli._run_ingest = real
        db.ROOT, autotailor.purge_old = real_root, real_purge
    report = next((tmp / "reports").glob("digest-*.md")).read_text(encoding="utf-8")
    assert "2 new listing(s) from 1 job-alert email(s)" in report, report


REPLY = (b"From: Contoso Demo Recruiting <talent@contoso.example>\r\nSubject: Next steps\r\n"
         b"Message-ID: <r1@contoso.example>\r\n\r\nThanks for applying. We'd like to schedule a call with you.")
STRANGER = (b"From: Someone <a@elsewhere.example>\r\nSubject: Lunch?\r\n\r\n"
            b"We'd like to schedule a call about lunch.")


@check
@sandbox
def replies_from_employers_become_suggestions_only_when_turned_on(tmp, client):
    connect(client)
    with Database(tmp / "t.db") as d:
        d.jobs.upsert({"source": "manual", "company": "Contoso Demo", "title": "Support Lead",
                       "location": "Remote", "url": "https://example.test/c1", "description": "", "posted_at": None})
        d.jobs.set_status(1, "applied")
        d.commit()
    INBOX.update({b"7": ALERT, b"8": REPLY, b"9": STRANGER})
    assert client.post("/api/mail/check").get_json()["updates"] == 0  # off by default
    assert client.get("/api/reminders").get_json()["updates"] == []

    assert client.put("/api/mail/replies", json={"on": True}).get_json()["replies"] is True
    r = client.post("/api/mail/check").get_json()
    assert r["updates"] == 1, r
    assert b"8" in INBOX and b"9" in INBOX  # replies are never moved
    updates = client.get("/api/reminders").get_json()["updates"]
    assert [(u["job_id"], u["status"]) for u in updates] == [(1, "interviewing")], updates
    assert "schedule a call" in updates[0]["evidence"]
    assert client.post("/api/mail/check").get_json()["updates"] == 0  # same email, no repeat

    assert client.post(f"/api/suggestions/{updates[0]['id']}", json={"accept": True}).status_code == 200
    with Database(tmp / "t.db") as d:
        assert d.jobs.get(1)["status"] == "interviewing"
    assert client.post(f"/api/suggestions/{updates[0]['id']}", json={"accept": True}).status_code == 404
    assert client.get("/api/reminders").get_json()["updates"] == []


@check
def mail_json_is_git_ignored():
    gitignore = (Path(__file__).resolve().parent.parent / ".gitignore").read_text(encoding="utf-8")
    assert "\nmail.json\n" in gitignore
    assert os.path.basename(str(mailbox.SETTINGS_PATH)) == "mail.json"


if __name__ == "__main__":
    main()
