"""Клиент Microsoft Update Catalog: поиск, проверка HWID, скачивание драйверов.

Каталог отдаёт только WHQL-подписанные пакеты, которые Microsoft распространяет
через Windows Update, поэтому их можно безопасно переносить на офлайн-машину.
"""

from __future__ import annotations

import html as html_mod
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
SEARCH_URL = "https://www.catalog.update.microsoft.com/Search.aspx?q={q}"
DETAILS_URL = "https://www.catalog.update.microsoft.com/ScopedViewInline.aspx?updateid={guid}"
DOWNLOAD_URL = "https://www.catalog.update.microsoft.com/DownloadDialog.aspx"

GUID_IN_ROW = re.compile(r'goToDetails\("([0-9a-fA-F-]{36})"\)')
HWID_RE = re.compile(r"(usb\\vid_[0-9a-f]{4}&pid_[0-9a-f]{4})", re.I)


def _get(url: str, data: bytes | None = None, referer: str | None = None, timeout: int = 25) -> bytes:
    headers = {"User-Agent": UA}
    if referer:
        headers["Referer"] = referer
    if data is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _cells(row: str) -> list[str]:
    raw = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
    out = []
    for cell in raw:
        text = re.sub(r"<[^>]+>", "", cell)
        out.append(re.sub(r"\s+", " ", html_mod.unescape(text)).strip())
    return out


@dataclass
class Candidate:
    guid: str
    title: str
    products: str
    classification: str
    date: str
    version: str
    size: str
    hwids: list[str] = field(default_factory=list)

    @property
    def date_obj(self) -> datetime:
        for fmt in ("%m/%d/%Y", "%Y/%m/%d", "%m/%d/%Y %I:%M:%S %p"):
            try:
                return datetime.strptime(self.date.split(" ")[0], fmt)
            except ValueError:
                continue
        return datetime(1970, 1, 1)


def search(query: str) -> list[Candidate]:
    url = SEARCH_URL.format(q=urllib.parse.quote(query))
    page = _get(url).decode("utf-8", "replace")
    results: list[Candidate] = []
    for match in re.finditer(r'<tr id="([0-9a-fA-F-]{36})_R(\d+)"(.*?)</tr>', page, re.S):
        guid, row = match.group(1), match.group(3)
        if not GUID_IN_ROW.search(row):
            continue
        cells = _cells(row)
        if cells and not cells[0]:
            cells = cells[1:]
        results.append(
            Candidate(
                guid=guid,
                title=cells[0] if cells else "",
                products=cells[1] if len(cells) > 1 else "",
                classification=cells[2] if len(cells) > 2 else "",
                date=cells[3] if len(cells) > 3 else "",
                version=cells[4] if len(cells) > 4 else "",
                size=cells[5] if len(cells) > 5 else "",
            )
        )
    return results


def details(guid: str) -> dict:
    page = _get(DETAILS_URL.format(guid=guid)).decode("utf-8", "replace")
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page))
    text = html_mod.unescape(text)
    hwids = sorted({m.group(1).lower() for m in HWID_RE.finditer(text)})

    def field(name: str) -> str:
        m = re.search(re.escape(name) + r"\s*:?\s*([^:]{0,80})", text)
        return m.group(1).strip() if m else ""

    arch = ""
    m = re.search(r"Architecture\s*:?\s*(AMD64|ARM64|x86|Itanium)", text, re.I)
    if m:
        arch = m.group(1).upper()
    return {
        "hwids": hwids,
        "arch": arch,
        "title": field("Title"),
        "version": field("Version"),
        "date": field("Last Modified"),
        "text": text,
    }


def download_url(guid: str) -> str:
    payload = (
        'updateIDs=[{"size":0,"updateID":"%s","uidInfo":"%s"}]'
        "&updateIDsBlockedForImport=&wsusApiPresent=&contentImport="
        "&sku=&serverName=&ssl=&portNumber=&version=" % (guid, guid)
    ).encode()
    page = _get(DOWNLOAD_URL, data=payload,
                referer="https://www.catalog.update.microsoft.com/").decode("utf-8", "replace")
    urls = re.findall(r"(https?://[^\"'\\ ]+\.(?:cab|exe|msu|zip))", page)
    if not urls:
        raise RuntimeError("каталог не вернул ссылку на файл для %s" % guid)
    return urls[0]


def download(guid: str, dest_path, progress=None) -> str:
    """Скачивает пакет, сообщая прогресс: progress(получено, всего)."""
    url = download_url(guid)
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                              "Referer": "https://www.catalog.update.microsoft.com/"})
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    got, total = 0, 0
    with urllib.request.urlopen(req, timeout=30) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        with open(dest_path, "wb") as file:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                file.write(chunk)
                got += len(chunk)
                if progress:
                    progress(got, total)
    if progress:
        progress(got, got or total)
    return url
