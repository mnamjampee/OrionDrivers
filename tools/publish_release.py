"""Публикует новую версию: коммит, тег, push и GitHub Release с архивом.

    python tools/bump_version.py --minor     # поднять версию
    tools\\build_exe.bat                      # пересобрать exe
    python tools\\publish_release.py          # закоммитить, поставить тег, залить релиз

Токен берётся из Windows Credential Manager (git-credential-manager) или из GITHUB_TOKEN.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ZIP_NAME = "OrionDrivers_%s-portable.zip"
API = "https://api.github.com"
UA = "OrionDrivers-publisher"


def env_value(name: str) -> str:
    return os.environ.get(name, "")


def github_credentials() -> tuple[str, str]:
    """Логин и токен: сначала GITHUB_TOKEN, потом Credential Manager."""
    token = env_value("GITHUB_TOKEN") or env_value("GH_TOKEN")
    if token:
        return env_value("GITHUB_USER") or "mnamjampee", token

    gcm = Path(r"C:\Program Files\Git\ucrt64\bin\git-credential-manager.exe")
    if not gcm.exists():
        raise RuntimeError("нет GITHUB_TOKEN и не найден git-credential-manager")
    env = dict(os.environ)
    env.update({"GCM_INTERACTIVE": "never", "GCM_NO_UI": "1"})
    out = subprocess.run([str(gcm), "get"], input="protocol=https\nhost=github.com\n\n",
                         capture_output=True, text=True, timeout=30, env=env).stdout
    user = secret = ""
    for line in out.splitlines():
        if line.startswith("username="):
            user = line.split("=", 1)[1]
        elif line.startswith("password="):
            secret = line.split("=", 1)[1]
    if not secret:
        raise RuntimeError("нет токена в Credential Manager")
    return user, secret


def git(args: list[str], secret: str) -> tuple[int, str]:
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    proc = subprocess.run(["git"] + args, cwd=str(ROOT), capture_output=True,
                          text=True, timeout=300, env=env)
    return proc.returncode, ((proc.stdout or "") + (proc.stderr or "")).replace(secret, "***").strip()


def commit(message: str, secret: str) -> str:
    """Коммит с сообщением в UTF-8 (через файл, иначе git ломает кириллицу)."""
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".txt", delete=False) as handle:
        handle.write(message + "\n")
        path = handle.name
    try:
        code, out = git(["-c", "i18n.commitEncoding=utf-8", "commit", "-F", path], secret)
    finally:
        Path(path).unlink(missing_ok=True)
    return out.splitlines()[0] if out else ""


def api(method: str, path: str, secret: str, payload: dict | None = None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(API + path, data=data, method=method, headers={
        "Authorization": "Bearer " + secret,
        "Accept": "application/vnd.github+json",
        "User-Agent": UA,
        "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, {"error": exc.read().decode("utf-8", "replace")[:400]}


def main() -> int:
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    tag = "v" + version
    zip_path = ROOT.parent / (ZIP_NAME % tag)
    if not zip_path.exists():
        print("нет архива:", zip_path)
        return 1

    notes_path = ROOT / "release-notes" / ("release-%s.md" % tag)
    if notes_path.exists():
        notes = notes_path.read_text(encoding="utf-8")
    else:
        notes = "Сборка %s. Подробности — CHANGELOG.md." % tag

    user, secret = github_credentials()
    owner = user
    message = "v%s: см. CHANGELOG.md" % version

    git(["add", "-A"], secret)
    head = commit(message, secret)
    print("commit:", head or "нет изменений")

    code, out = git(["-c", "i18n.commitEncoding=utf-8", "tag", "-fa", tag, "-m", message], secret)
    print("tag:", "ок" if code == 0 else out)

    url = "https://%s:%s@github.com/%s/OrionDrivers.git" % (user, secret, owner)
    code, out = git(["-c", "http.sslBackend=openssl", "push", url, "main", "--tags", "--force"], secret)
    print("push:", "ок" if code == 0 else "ошибка")
    if code != 0:
        print(out[:800])
        return 1

    status, release = api("GET", "/repos/%s/OrionDrivers/releases/tags/%s" % (owner, tag), secret)
    if status == 200:
        for asset in release.get("assets", []):
            api("DELETE", "/repos/%s/OrionDrivers/releases/assets/%d" % (owner, asset["id"]), secret)
        status, release = api("PATCH", "/repos/%s/OrionDrivers/releases/%d" % (owner, release["id"]),
                              secret, {"body": notes})
    else:
        status, release = api("POST", "/repos/%s/OrionDrivers/releases" % owner, secret, {
            "tag_name": tag,
            "name": "OrionDrivers %s" % tag,
            "body": notes,
            "draft": False,
            "prerelease": False,
        })
    if status not in (200, 201):
        print("релиз:", status, release)
        return 1

    upload = release["upload_url"].split("{")[0] + "?name=" + zip_path.name
    data = zip_path.read_bytes()
    req = urllib.request.Request(upload, data=data, method="POST", headers={
        "Authorization": "Bearer " + secret,
        "Accept": "application/vnd.github+json",
        "User-Agent": UA,
        "Content-Type": "application/zip",
        "Content-Length": str(len(data)),
    })
    with urllib.request.urlopen(req, timeout=900) as resp:
        asset = json.loads(resp.read())
    print("релиз:", release["html_url"])
    print("ассет:", asset["name"], round(asset["size"] / 1048576, 1), "МБ")
    return 0


if __name__ == "__main__":
    sys.exit(main())
