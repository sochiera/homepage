from __future__ import annotations

import hashlib
from html.parser import HTMLParser
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "scripts/build_site.py"
PARLO = json.loads((ROOT / "static/pobierz/parlo-wersja.json").read_text())


def manuscript(title: str, chaptered: bool = False) -> str:
    if not chaptered:
        return f"# {title}\n\n**ważne**\n\n---\n\n*finał*\n"
    chunks = [f"# {title}"]
    romans = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV", "XV", "XVI")
    for index, roman in enumerate(romans):
        chunks += [f'<h3 align="center">{roman}</h3>', f'<h4 align="center">{"Natan" if index % 2 == 0 else "Joram"}</h4>', "Tekst *kursywą*.", '<p align="center">*  *  *</p>', "---"]
    return "\n\n".join(chunks) + "\n"


PROTECTED_MARKING = "Poufny-pies-99"

@pytest.fixture
def writing(tmp_path: Path) -> Path:
    root = tmp_path / "writing"
    (root / "Dobry_Ojciec").mkdir(parents=True)
    (root / "Kartka").mkdir()
    (root / "Mikroblog_2026").mkdir()
    (root / "Dobry_Ojciec/opowiadanie.md").write_text(manuscript("Dobry Ojciec", True), encoding="utf-8")
    (root / "Dobry_Ojciec/der_gute_vater.md").write_text("> Deutsche Übersetzung.\n\n" + manuscript("Der gute Vater", True), encoding="utf-8")
    (root / "Kartka/kartka.md").write_text(manuscript("Kartka"), encoding="utf-8")
    (root / "Mikroblog_2026/mikroblog_2026.md").write_text(
        "# Mikroblog 2026\n\n## 23 września 2026\n\n> Cytat.\n\nPierwszy wpis.\n",
        encoding="utf-8",
    )
    return root

@pytest.fixture
def locked(writing: Path, tmp_path: Path) -> dict:
    source = writing / "Mikroblog_2026/mikroblog_2026.md"
    source.write_text(source.read_text(encoding="utf-8") + f"\n## 24 września 2026\n\nTajny akapit {PROTECTED_MARKING}.\n\n> Blok *poufny*.\n", encoding="utf-8")
    protected_file = tmp_path / "protected.toml"
    protected_file.write_text(
        'schema_version = 1\nkdf = "pbkdf2-sha256"\niterations = 600000\n\n[[entries]]\nsource = "Mikroblog_2026/mikroblog_2026.md"\nheading = "24 września 2026"\n',
        encoding="utf-8",
    )
    password_file = tmp_path / "secrets.password"
    password_file.write_text("bardzo-dobre-haslo-", encoding="utf-8")
    password_file.chmod(0o600)
    return {"writing": writing, "protected": protected_file, "password": password_file}


def build(writing: Path, output: Path, *, cwd: Path = ROOT, protected: Path | None = None, password: Path | None = None) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, str(BUILDER), "--writing-root", str(writing), "--output", str(output)]
    if protected: command += ["--protected-file", str(protected)]
    if password: command += ["--password-file", str(password)]
    return subprocess.run(command, cwd=cwd, text=True, capture_output=True)


class Anchors(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items = []
        self.href = None
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = dict(attrs).get("href")
            self.text = []

    def handle_data(self, data):
        if self.href is not None:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.href is not None:
            self.items.append((self.href, "".join(self.text).strip()))
            self.href = None


def test_build_outputs_exact_routes_and_metadata(writing: Path, tmp_path: Path):
    out = tmp_path / "site"
    result = build(writing, out)
    assert result.returncode == 0, result.stderr
    expected = {
        "index.html", "opowiadania/index.html", "opowiadania/dobry-ojciec/index.html",
        "opowiadania/kartka/index.html", "mikroblog/index.html", "styles.css", "favicon.svg",
        "o-mnie/index.html", "biblioteka/index.html",
        "build-manifest.json", "js/privacy.js", "pobierz/mealspire-1.2.apk", "pobierz/mealspire-1.3.apk", "pobierz/mealspire-1.4.apk", "pobierz/mealspire-1.5.apk", "pobierz/mealspire-1.6.apk", "pobierz/mealspire-1.7.apk", "pobierz/mealspire-1.8.apk", "pobierz/mealspire-wersja.json", "pobierz/parlo-0.2.0.5.apk", "pobierz/parlo-0.2.0.6.apk", "pobierz/parlo-0.2.0.7.apk", f"pobierz/parlo-{PARLO['versionName']}.apk", "pobierz/parlo-wersja.json", "pobierz/parlo.apk",
        "img/jan-sochiera.jpg", "img/czekany-2026.webp", "fonts/newsreader.woff2", "fonts/newsreader-italic.woff2", "fonts/OFL.txt", "llms.txt",
    }
    assert {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()} == expected
    home = (out / "index.html").read_text()
    anchors = Anchors(); anchors.feed(home)
    assert anchors.items == [
        ("/o-mnie/", "O mnie"),
        ("/opowiadania/", "Opowiadania"),
        ("/mikroblog/", "Mikroblog"),
        ("https://malowanie.sochiera.pl/", "Otwórz generator"),
        ("/poker/", "Otwórz Poker"),
        ("/mafia/", "Otwórz Mafię"),
        ("/pobierz/mealspire-1.8.apk", "Mealspire — aplikacja na Androida (APK 1.8)"),
        ("https://github.com/sochiera/italiano#readme", "Opis projektu Parlo"),
        (f"/pobierz/parlo-{PARLO['versionName']}.apk", f"Parlo — aplikacja na Androida (APK {PARLO['versionName']})"),
        ("https://www.credly.com/badges/0a0f325f-21dc-4778-a0cf-f7205d1469b4/public_url", "Claude Certified Developer – Professional (Credly)"),
        ("https://github.com/sochiera", "GitHub"),
        ("https://www.linkedin.com/in/jan-sochiera-a98bb7a8/", "LinkedIn"),
    ]
    assert "Wybierz, dokąd chcesz przejść." in home
    assert '<img class="portrait" src="/img/jan-sochiera.jpg"' in home and 'alt="Jan Sochiera, portret"' in home
    assert 'href="/malowanie-po-numerach/"' not in home
    assert "/biblioteka/" not in home
    library = (out / "biblioteka/index.html").read_text()
    assert 'name="robots" content="noindex,nofollow"' in library
    assert 'action="/biblioteka/"' in library and "<script" not in library.lower()
    assert 'name="robots"' not in home
    about = (out / "o-mnie/index.html").read_text()
    assert 'name="robots"' not in about
    assert all(value in about for value in (
        "Sii Poland", "Nokia", "github.com/sochiera", "linkedin.com",
    ))
    stories_index = (out / "opowiadania/index.html").read_text()
    assert "Dobry Ojciec" in stories_index and "Kartka" in stories_index
    assert "Mikroblog" not in stories_index
    microblog = (out / "mikroblog/index.html").read_text()
    assert all(value in microblog for value in (
        "Mikroblog 2026", "23 września 2026", "<blockquote>", "Cytat.", "Pierwszy wpis.",
    ))
    assert 'href="/opowiadania/"' not in microblog
    assert 'href="/"' in microblog
    assert '<script defer src="/js/privacy.js"></script>' in microblog
    assert microblog.count("<script") == 1
    assert not (out / "de").exists()
    for rel in expected:
        if rel.endswith(".html"):
            html = (out / rel).read_text()
            assert 'name="viewport"' in html and (rel == "mikroblog/index.html") == ("<script" in html)
            assert not re.search(r'<(?:script|img)[^>]+src="https?://', html)
            assert not re.search(r'<link[^>]+rel="(?:stylesheet|icon)"[^>]+href="https?://', html)


def test_hidden_translation_is_not_published_and_source_is_preserved(writing: Path, tmp_path: Path):
    out = tmp_path / "site"
    source = writing / "Dobry_Ojciec/der_gute_vater.md"
    original = source.read_bytes()
    assert build(writing, out).returncode == 0
    assert source.read_bytes() == original
    assert not (out / "de").exists()
    pl = (out / "opowiadania/dobry-ojciec/index.html").read_text()
    assert pl.count('<h2 class="chapter">') == 16
    assert pl.count('<h3 class="chapter-name">Natan</h3>') == 8
    assert pl.count('<h3 class="chapter-name">Joram</h3>') == 8
    assert "align=" not in pl and "\n---\n" not in pl and 'class="sep"' in pl
    for artifact in out.rglob("*"):
        if artifact.is_file() and artifact.suffix in {".html", ".txt", ".json"}:
            text = artifact.read_text()
            assert all(value not in text for value in ("der-gute-vater", "der_gute_vater", "Der gute Vater", "Wersja niemiecka", 'hreflang="de"'))
    assert "<hr>" in (out / "opowiadania/kartka/index.html").read_text()
    # An unpublished source is never read or required by the public builder.
    source.unlink()
    assert build(writing, out).returncode == 0


def test_manifest_is_complete_deterministic_and_private(writing: Path, tmp_path: Path):
    first, second = tmp_path / "one", tmp_path / "two"
    assert build(writing, first).returncode == build(writing, second).returncode == 0
    assert (first / "build-manifest.json").read_bytes() == (second / "build-manifest.json").read_bytes()
    manifest = json.loads((first / "build-manifest.json").read_text())
    assert str(writing) not in json.dumps(manifest)
    assert {item["path"] for item in manifest["sources"]} == {
        "Dobry_Ojciec/opowiadanie.md",
        "Kartka/kartka.md",
        "Mikroblog_2026/mikroblog_2026.md",
    }
    for item in manifest["artifacts"]:
        assert hashlib.sha256((first / item["path"]).read_bytes()).hexdigest() == item["sha256"]


@pytest.mark.parametrize("mutation", ["missing", "wrong_h1", "raw_html", "symlink"])
def test_bad_sources_fail_without_replacing_previous_output(writing: Path, tmp_path: Path, mutation: str):
    out = tmp_path / "site"
    assert build(writing, out).returncode == 0
    marker = (out / "index.html").read_bytes()
    target = writing / "Kartka/kartka.md"
    if mutation == "missing": target.unlink()
    elif mutation == "wrong_h1": target.write_text("# Nie Kartka\n")
    elif mutation == "raw_html": target.write_text("# Kartka\n<script>x</script>\n")
    else:
        outside = tmp_path / "outside.md"; outside.write_text("# Kartka\n")
        target.unlink(); target.symlink_to(outside)
    assert build(writing, out).returncode != 0
    assert (out / "index.html").read_bytes() == marker


def test_output_inside_tracked_source_is_rejected(writing: Path):
    assert build(writing, ROOT / "site").returncode != 0


def test_repository_does_not_track_generated_or_manuscript_text():
    tracked = subprocess.check_output(["git", "ls-files"], cwd=ROOT, text=True).splitlines()
    assert not any(p == "site" or p.startswith(("site/", ".build/")) for p in tracked)
    writing_root = Path("/home/jan/Sources/writing")
    if writing_root.is_dir():
        tracked_text = "\n".join((ROOT / path).read_bytes().decode("utf-8", errors="ignore") for path in tracked)
        for relative in (
            "Dobry_Ojciec/opowiadanie.md",
            "Kartka/kartka.md",
            "Dobry_Ojciec/der_gute_vater.md",
            "Mikroblog_2026/mikroblog_2026.md",
        ):
            for paragraph in (writing_root / relative).read_text(encoding="utf-8").split("\n\n"):
                if len(paragraph) >= 80 and not paragraph.startswith(("#", "<")):
                    assert paragraph not in tracked_text


def html_unescape(payload: str) -> str:
    import html
    return html.unescape(payload)


def module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_site", BUILDER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_repository_without_protected_file_builds_unchanged(writing: Path, tmp_path: Path):
    out = tmp_path / "site"
    assert build(writing, out).returncode == 0
    microblog = (out / "mikroblog/index.html").read_text()
    assert 'section class="locked-entry"' not in microblog
    assert html_unescape("") == ""


def test_protected_entry_is_locked_and_not_leaked(locked: dict, tmp_path: Path):
    out = tmp_path / "site"
    result = build(locked["writing"], out, protected=locked["protected"], password=locked["password"])
    assert result.returncode == 0, result.stderr
    microblog = (out / "mikroblog/index.html").read_text()
    assert "24 września 2026" in microblog  # heading stays public
    assert PROTECTED_MARKING not in microblog and "Tajny akapit" not in microblog
    assert 'section class="locked-entry" data-protected="' in microblog
    js = (out / "js/privacy.js").read_text()
    assert "PBKDF2" in js and "AES-GCM" in js and "sochiera/blog-v1" in js
    # decrypt roundtrip mirrors the browser parameter set
    import base64, json as jsonmod
    site = module()
    match = re.search(r'data-protected="([^"]*)"', microblog)
    payload = jsonmod.loads(html_unescape(match.group(1)))
    assert set(payload) == {"v", "i", "s", "n", "c"}
    plaintext = site.decrypt_proof(
        locked["password"].read_bytes().strip(),
        base64.b64decode(payload["s"]), base64.b64decode(payload["n"]), base64.b64decode(payload["c"]),
        site.PROTECTED_AAD,
    ).decode("utf-8")
    assert PROTECTED_MARKING in plaintext and plaintext.startswith("<") and "&lt;" not in plaintext
    # wrong password must fail
    from cryptography.exceptions import InvalidTag
    with pytest.raises(InvalidTag):
        site.decrypt_proof(b"wrong-password", base64.b64decode(payload["s"]), base64.b64decode(payload["n"]), base64.b64decode(payload["c"]), site.PROTECTED_AAD)
    # salt and nonce are random per build
    second = tmp_path / "site2"
    assert build(locked["writing"], second, protected=locked["protected"], password=locked["password"]).returncode == 0
    assert re.search(r'data-protected="([^"]*)"', (second / "mikroblog/index.html").read_text()).group(1) != match.group(1)


def test_protected_entries_require_password_file(locked: dict, tmp_path: Path):
    out = tmp_path / "site"
    result = build(locked["writing"], out, protected=locked["protected"])
    assert result.returncode != 0 and "password file" in result.stderr


@pytest.mark.parametrize("mode, expected_ok", [(0o600, True), (0o644, False), (0o666, False)])
def test_password_file_permissions_are_enforced(locked: dict, tmp_path: Path, mode: int, expected_ok: bool):
    locked["password"].chmod(mode)
    out = tmp_path / "site"
    result = build(locked["writing"], out, protected=locked["protected"], password=locked["password"])
    assert (result.returncode == 0) == expected_ok


def test_unknown_protected_heading_fails(locked: dict, tmp_path: Path):
    (locked["writing"] / "Mikroblog_2026/mikroblog_2026.md").write_text(
        "# Mikroblog 2026\n\n## 23 września 2026\n\nPierwszy wpis.\n", encoding="utf-8",
    )
    result = build(locked["writing"], tmp_path / "site", protected=locked["protected"], password=locked["password"])
    assert result.returncode != 0 and "missing" in result.stderr


def test_empty_protected_file_builds_all_public(writing: Path, tmp_path: Path):
    protected = tmp_path / "protected-empty.toml"
    protected.write_text('schema_version = 1\nkdf = "pbkdf2-sha256"\niterations = 600000\nentries = []\n', encoding="utf-8")
    out = tmp_path / "site"
    assert build(writing, out, protected=protected).returncode == 0
    assert 'section class="locked-entry"' not in (out / "mikroblog/index.html").read_text()


def test_microblog_entries_are_dated_and_newest_first(locked: dict, tmp_path: Path):
    source = locked["writing"] / "Mikroblog_2026/mikroblog_2026.md"
    source.write_text(source.read_text(encoding="utf-8") + "\n## 3 października 2026\n\nNajnowszy.\n\n## 1 września 2026\n\nNajstarszy.\n", encoding="utf-8")
    out = tmp_path / "site"
    result = build(locked["writing"], out, protected=locked["protected"], password=locked["password"])
    assert result.returncode == 0, result.stderr
    microblog = (out / "mikroblog/index.html").read_text()
    dates = re.findall(r'<h2 id="[^"]+"><time datetime="([0-9-]+)">([^<]+)</time></h2>', microblog)
    assert dates == [
        ("2026-10-03", "3 października 2026"), ("2026-09-24", "24 września 2026"),
        ("2026-09-23", "23 września 2026"), ("2026-09-01", "1 września 2026"),
    ]
    assert microblog.count("<h2") == len(dates)


@pytest.mark.parametrize("heading", ["Bez daty", "31 września 2026", "23 wrzesnia 2026", "23 września 2026"])
def test_microblog_rejects_undated_invalid_or_duplicate_headings(writing: Path, tmp_path: Path, heading: str):
    source = writing / "Mikroblog_2026/mikroblog_2026.md"
    source.write_text(source.read_text(encoding="utf-8") + f"\n## {heading}\n\nWpis.\n", encoding="utf-8")
    result = build(writing, tmp_path / "site")
    assert result.returncode != 0 and "date" in result.stderr


def test_home_project_rows_have_expandable_descriptions(writing: Path, tmp_path: Path):
    out = tmp_path / "site"
    assert build(writing, out).returncode == 0
    home = (out / "index.html").read_text()
    rows = re.findall(r'<li class="row( project)?">(.*?)</li>', home, re.S)
    assert len(rows) == 8
    assert [bool(kind) for kind, _ in rows] == [False] * 3 + [True] * 5
    for _, row in rows[3:]:
        # The project heading is the disclosure toggle; the description is in the HTML without any script.
        summary = re.search(r'<details class="project-more"><summary>(.*?)</summary>\s*<p class="row-desc">[^<]{40,}', row, re.S)
        assert summary and '<span class="row-title">' in summary.group(1) and "<a " not in summary.group(1)
        # The link that opens the project is a separate control after the toggle.
        assert row.index("</details>") < row.index('<p class="project-open') < row.index("<a ")
    assert all("<details" not in row for _, row in rows[:3])


def test_home_bio_and_career_placement(writing: Path, tmp_path: Path):
    out = tmp_path / "site"
    assert build(writing, out).returncode == 0
    home = (out / "index.html").read_text()
    lede = re.search(r'<p class="lede">(.*?)</p>', home, re.S).group(1).replace("&nbsp;", " ")
    assert "wciągnął" not in home and all(word in lede for word in ("2013", "C++", "Python", "język macierzysty", "drugą specjalizacją", "AI", "modele", "agentów", "harnessy", "rozwijania swoich projektów"))
    assert all(value not in home for value in ("Sii Poland", "Nokia", "Technical Leader", 'class="facts"', "piszę opowiadania", "orkiestrator", "po niemiecku", "tylko dla bliskich"))
    about = (out / "o-mnie/index.html").read_text()
    assert "Technical Leader" in about and "Sii Poland" in about
    assert "rozwijania swoich projektów" in about
    assert all(value not in about for value in ("orkiestrator", "Ostatnie projekty", "Twórczość literacka", "Agent Loop"))


def test_home_embeds_credly_certification(writing: Path, tmp_path: Path):
    out = tmp_path / "site"
    result = build(writing, out)
    assert result.returncode == 0, result.stderr
    home = (out / "index.html").read_text()
    badge_id = "0a0f325f-21dc-4778-a0cf-f7205d1469b4"
    frame = f'https://www.credly.com/embedded_badge/{badge_id}'
    assert home.count(f'<iframe src="{frame}" width="150" height="270"') == 1
    assert "<script" not in home.lower()
    assert f'href="https://www.credly.com/badges/{badge_id}/public_url"' in home
    assert frame not in (out / "o-mnie/index.html").read_text()


def test_llms_txt_lists_only_public_pages(locked: dict, tmp_path: Path):
    out = tmp_path / "site"
    result = build(locked["writing"], out, protected=locked["protected"], password=locked["password"])
    assert result.returncode == 0, result.stderr
    llms = (out / "llms.txt").read_text(encoding="utf-8")
    assert llms.startswith("# Jan Sochiera\n\n> ") and "rozwijania swoich projektów" in llms
    assert "orkiestrator" not in llms and "pisze opowiadania" not in llms
    for url in ("https://sochiera.pl/o-mnie/", "https://sochiera.pl/opowiadania/kartka/",
                "https://sochiera.pl/mikroblog/", "https://malowanie.sochiera.pl/", "https://sochiera.pl/poker/",
                "https://github.com/sochiera/italiano#readme"):
        assert f"]({url})" in llms
    assert "biblioteka" not in llms and ".apk" not in llms and "&amp;" not in llms
    assert PROTECTED_MARKING not in llms
    for page in out.rglob("*.html"):
        assert '<link rel="alternate" type="text/plain" href="/llms.txt"' in page.read_text()


def test_home_keeps_mealspire_publisher_contract(writing: Path, tmp_path: Path):
    """mealspire deploy/publish-vps.py rewrites exactly this anchor in the live index.html."""
    out = tmp_path / "site"
    assert build(writing, out).returncode == 0
    pattern = re.compile(r'<a href="/pobierz/mealspire-([0-9]+\.[0-9]+)\.apk" download>Mealspire — aplikacja na Androida \(APK \1\)</a>')
    assert len(pattern.findall((out / "index.html").read_text())) == 1


def test_base_path_preview_is_isolated_and_noindex(locked: dict, tmp_path: Path):
    out = tmp_path / "preview"
    command_out = build(locked["writing"], out, protected=locked["protected"], password=locked["password"])
    assert command_out.returncode == 0
    result = subprocess.run([sys.executable, str(BUILDER), "--writing-root", str(locked["writing"]), "--output", str(out),
                             "--protected-file", str(locked["protected"]), "--password-file", str(locked["password"]), "--base-path", "/v2"],
                            cwd=ROOT, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    for page in out.rglob("*.html"):
        html = page.read_text()
        assert 'name="robots" content="noindex,nofollow"' in html and 'class="preview-flag"' in html
        for link in re.findall(r'(?:href|src|action)="(/[^"]*)"', html):
            assert link.startswith(("/v2/", "/poker/", "/mafia/", "/malowanie-po-numerach/", "/pobierz/")), (page, link)
    home = (out / "index.html").read_text()
    assert "](https://sochiera.pl/v2/o-mnie/)" in (out / "llms.txt").read_text() and "](https://sochiera.pl/poker/)" in (out / "llms.txt").read_text()
    assert 'href="/v2/o-mnie/"' in home and 'href="/poker/"' in home and 'href="/pobierz/mealspire-1.8.apk" download' in home
    microblog = (out / "mikroblog/index.html").read_text()
    assert '<script defer src="/v2/js/privacy.js"></script>' in microblog and 'href="/v2/"' in microblog
    assert PROTECTED_MARKING not in microblog and 'section class="locked-entry" data-protected="' in microblog


@pytest.mark.parametrize("base", ["v2", "/v2/", "/../x", "/V2", "/a/b"])
def test_base_path_is_constrained(writing: Path, tmp_path: Path, base: str):
    result = subprocess.run([sys.executable, str(BUILDER), "--writing-root", str(writing), "--output", str(tmp_path / "site"), "--base-path", base],
                            cwd=ROOT, text=True, capture_output=True)
    assert result.returncode != 0 and "base path" in result.stderr


def load_builder():
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_site", BUILDER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_parlo_link_comes_from_metadata_naming_the_official_apk():
    assert PARLO["releaseTag"] == f"android-native-v{PARLO['versionName']}"
    apk = ROOT / f"static/pobierz/parlo-{PARLO['versionName']}.apk"
    assert apk.stat().st_size == PARLO["size"]
    assert hashlib.sha256(apk.read_bytes()).hexdigest() == PARLO["sha256"]
    # Previously published APKs stay downloadable.
    for old in ("0.2.0.5", "0.2.0.6"):
        assert (ROOT / f"static/pobierz/parlo-{old}.apk").is_file()
    assert "parlo-0." not in (ROOT / "layouts/home.html").read_text()


@pytest.mark.parametrize("drift, reason", [
    ("missing_apk", "not published"),
    ("wrong_version", "not published"),
    ("bad_hash", "checksum"),
    ("bad_size", "checksum"),
    ("tag_mismatch", "release tag"),
])
def test_build_refuses_parlo_metadata_drift(tmp_path: Path, drift: str, reason: str):
    builder = load_builder()
    static = tmp_path / "static"
    (static / "pobierz").mkdir(parents=True)
    metadata = dict(PARLO)
    apk = f"pobierz/parlo-{metadata['versionName']}.apk"
    shutil.copy2(ROOT / "static" / apk, static / apk)
    if drift == "missing_apk":
        (static / apk).unlink()
    elif drift == "wrong_version":
        metadata |= {"versionName": "9.9.9.9", "releaseTag": "android-native-v9.9.9.9"}
    elif drift == "bad_hash":
        metadata["sha256"] = "0" * 64
    elif drift == "bad_size":
        metadata["size"] += 1
    else:
        metadata["releaseTag"] = "android-native-v0.2.0.6"
    (static / "pobierz/parlo-wersja.json").write_text(json.dumps(metadata))
    with pytest.raises(ValueError, match=reason):
        builder.load_parlo(static)
    metadata_ok = dict(PARLO)
    (static / "pobierz/parlo-wersja.json").write_text(json.dumps(metadata_ok))
    if drift != "missing_apk":
        assert builder.load_parlo(static)["href"] == "/" + apk


def test_stable_parlo_alias_is_the_same_verified_release_asset(writing: Path, tmp_path: Path):
    out = tmp_path / "site"
    result = build(writing, out)
    assert result.returncode == 0, result.stderr
    versioned = out / f"pobierz/parlo-{PARLO['versionName']}.apk"
    alias = out / "pobierz/parlo.apk"
    assert alias.read_bytes() == versioned.read_bytes()
    assert hashlib.sha256(alias.read_bytes()).hexdigest() == PARLO["sha256"]
    assert not alias.is_symlink()
    entries = {e["path"]: e["sha256"] for e in json.loads((out / "build-manifest.json").read_text())["artifacts"]}
    assert entries["pobierz/parlo.apk"] == entries[f"pobierz/parlo-{PARLO['versionName']}.apk"] == PARLO["sha256"]
    # The alias is generated, never a second source file in the repository.
    assert not (ROOT / "static/pobierz/parlo.apk").exists()
    assert '"pobierz/parlo.apk"' not in BUILDER.read_text().split("STATIC_FILES = ", 1)[1].split("\n", 1)[0]
