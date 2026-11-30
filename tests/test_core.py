import json
from pathlib import Path

import httpx
import pytest

from edu_by import session as sess
from edu_by import shadowsocks
from edu_by.browser import is_edu_by, pac_script
from edu_by.config import Settings, mask, mask_proxy


@pytest.fixture(autouse=True)
def _no_edu_env(monkeypatch):
    """Tests must not see EDU_* from the container or the developer's shell."""
    import os

    for key in [k for k in os.environ if k.startswith("EDU_")]:
        monkeypatch.delenv(key)


def make(tmp_path: Path, **kw) -> Settings:
    return Settings(_env_file=None, session_dir=tmp_path / ".session", **kw)


def test_effective_proxy_prefers_explicit(tmp_path):
    s = make(tmp_path, proxy="http://p:3128", ss_url="ss://x")
    assert s.effective_proxy == "http://p:3128"


def test_effective_proxy_from_shadowsocks(tmp_path):
    s = make(tmp_path, ss_url="ss://x", ss_local_port=1090)
    assert s.effective_proxy == "socks5h://127.0.0.1:1090"


def test_default_urls_and_host(tmp_path):
    s = make(tmp_path)
    assert s.login_url == "https://wp.brest-region.edu.by/"
    assert s.site_host == "wp.brest-region.edu.by"


def test_masking():
    assert mask("abcdefgh") == "****efgh"
    assert mask_proxy("socks5h://u:secret@h:1080") == "socks5h://***@h:1080"
    assert "secret" not in mask_proxy("socks5h://u:secret@h:1080")


def test_pac_routes_only_edu_by():
    pac = pac_script("socks5h://127.0.0.1:1080")
    assert "SOCKS5 127.0.0.1:1080" in pac
    assert 'dnsDomainIs(host, ".edu.by")' in pac
    assert 'return "DIRECT"' in pac


@pytest.mark.parametrize(
    ("url", "ok"),
    [
        ("https://wp.brest-region.edu.by/", True),
        ("https://edu.by", True),
        ("https://notedu.by", False),
        ("https://edu.by.evil.com", False),
    ],
)
def test_is_edu_by(url, ok):
    assert is_edu_by(url) is ok


def test_cookie_import_roundtrip(tmp_path):
    s = make(tmp_path)
    cookies = sess.parse_cookie_header(
        "Cookie: ASP.NET_SessionId=abc123; .ASPXAUTH=zz", s.site_host
    )
    assert sess.save_cookies(s, cookies) == 2
    assert oct(s.cookies_file.stat().st_mode & 0o777) == "0o600"
    jar = sess.load_cookies(s)
    assert jar.get("ASP.NET_SessionId") == "abc123"
    assert all("abc123" not in line for line in sess.cookie_summary(s))


def test_save_filters_foreign_cookies(tmp_path):
    s = make(tmp_path)
    n = sess.save_cookies(
        s,
        [
            {"name": "a", "value": "1", "domain": "wp.brest-region.edu.by", "path": "/"},
            {"name": "b", "value": "2", "domain": ".google.com", "path": "/"},
        ],
    )
    assert n == 1
    assert [c["name"] for c in json.loads(s.cookies_file.read_text())] == ["a"]


def test_parse_empty_cookie_header_fails():
    with pytest.raises(sess.SessionError):
        sess.parse_cookie_header("   ", "h")


def _check_with(tmp_path, handler):
    s = make(tmp_path)
    transport = httpx.MockTransport(handler)
    import edu_by.session as mod

    orig = mod.make_client
    mod.make_client = lambda settings, cookies=None: httpx.Client(
        transport=transport, cookies=cookies, follow_redirects=True
    )
    try:
        return sess.check(s, cookies=httpx.Cookies())
    finally:
        mod.make_client = orig


def test_check_valid(tmp_path):
    r = _check_with(tmp_path, lambda req: httpx.Response(200, text="<html>explorer</html>"))
    assert r.valid


def test_check_uses_is_session(tmp_path):
    def handler(req):
        if req.url.path.endswith("/IsSession"):
            return httpx.Response(200, json={"d": False})
        return httpx.Response(200, text="<html>explorer</html>")

    r = _check_with(tmp_path, handler)
    assert not r.valid and "IsSession" in r.reason


def test_check_redirect_to_login(tmp_path):
    def handler(req):
        if req.url.path == "/explorer.aspx":
            return httpx.Response(302, headers={"Location": "/?ReturnUrl=%2fexplorer.aspx"})
        return httpx.Response(200, text='<input type="password">')

    r = _check_with(tmp_path, handler)
    assert not r.valid


def test_shadowsocks_command_from_url(tmp_path, monkeypatch):
    monkeypatch.setattr(shadowsocks.shutil, "which", lambda b: "/usr/bin/sslocal")
    s = make(tmp_path, ss_url="ss://abc@host:8388", ss_local_port=1081)
    cmd = shadowsocks.build_command(s)
    assert cmd == ["/usr/bin/sslocal", "-b", "127.0.0.1:1081", "--server-url", "ss://abc@host:8388"]


def test_shadowsocks_config_drops_own_local(tmp_path, monkeypatch):
    monkeypatch.setattr(shadowsocks.shutil, "which", lambda b: "/usr/bin/sslocal")
    cfg = tmp_path / "ss.json"
    cfg.write_text(
        json.dumps({"server": "h", "server_port": 1, "password": "p", "local_port": 1080})
    )
    s = make(tmp_path, ss_config=cfg, ss_bind="0.0.0.0")
    cmd = shadowsocks.build_command(s)
    assert cmd[-2:] == ["-b", "0.0.0.0:1080"]
    written = json.loads(Path(cmd[2]).read_text())
    assert "local_port" not in written and written["server"] == "h"
    assert oct(Path(cmd[2]).stat().st_mode & 0o777) == "0o600"


def test_effective_proxy_direct_mode_beats_shadowsocks(tmp_path):
    s = make(tmp_path, interface="wlo1", ss_url="ss://x")
    assert s.effective_proxy == "http://127.0.0.1:1081"


def test_shadowsocks_missing_binary(tmp_path, monkeypatch):
    monkeypatch.setattr(shadowsocks.shutil, "which", lambda b: None)
    with pytest.raises(shadowsocks.ShadowsocksError):
        shadowsocks.build_command(make(tmp_path, ss_url="ss://x"))


# ---------- direct proxy ----------

import asyncio  # noqa: E402

from edu_by import direct_proxy  # noqa: E402


@pytest.mark.parametrize(
    ("value", "expected"),
    [("h:443", ("h", 443)), ("h", ("h", 443)), ("[::1]:8443", ("::1", 8443))],
)
def test_split_hostport(value, expected):
    assert direct_proxy._split_hostport(value, 443) == expected


def test_direct_proxy_connect_and_plain_http():
    async def scenario():
        async def upstream(r, w):
            data = await r.read(4096)
            w.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok|" + data)
            await w.drain()
            w.close()

        up = await asyncio.start_server(upstream, "127.0.0.1", 0)
        up_port = up.sockets[0].getsockname()[1]
        proxy = await direct_proxy.serve("127.0.0.1", 0, "lo", allowed=lambda h: True)
        p_port = proxy.sockets[0].getsockname()[1]

        # CONNECT tunnel
        r, w = await asyncio.open_connection("127.0.0.1", p_port)
        w.write(f"CONNECT 127.0.0.1:{up_port} HTTP/1.1\r\n\r\n".encode())
        assert b"200" in await r.readuntil(b"\r\n\r\n")
        w.write(b"hello")
        assert b"hello" in await r.read(4096)
        w.close()

        # absolute-URI plain HTTP is rewritten to origin-form
        r, w = await asyncio.open_connection("127.0.0.1", p_port)
        w.write(
            f"GET http://127.0.0.1:{up_port}/a?b=1 HTTP/1.1\r\nHost: x\r\nProxy-Connection: keep-alive\r\n\r\n".encode()
        )
        body = await r.read(4096)
        assert b"GET /a?b=1 HTTP/1.1" in body
        assert b"Proxy-Connection" not in body and b"Connection: close" in body
        w.close()

        # unreachable target -> 502
        r, w = await asyncio.open_connection("127.0.0.1", p_port)
        w.write(b"CONNECT 127.0.0.1:1 HTTP/1.1\r\n\r\n")
        assert b"502" in await r.read(4096)
        w.close()

        proxy.close()
        up.close()

    asyncio.run(scenario())


def test_http_client_proxies_only_edu_by(tmp_path):
    from edu_by.http import make_client

    s = make(tmp_path, interface="wlo1")
    with make_client(s) as c:
        proxied = {
            u: c._transport_for_url(httpx.URL(u)) is not c._transport
            for u in (
                "https://wp.brest-region.edu.by/",
                "https://edu.by/",
                "https://api.anthropic.com/",
                "https://notedu.by/",
                "https://github.com/",
            )
        }
    assert proxied == {
        "https://wp.brest-region.edu.by/": True,
        "https://edu.by/": True,
        "https://api.anthropic.com/": False,
        "https://notedu.by/": False,
        "https://github.com/": False,
    }


def test_browser_refuses_credentialed_proxy(tmp_path):
    from edu_by.browser import open_browser

    s = make(tmp_path, proxy="http://u:p@h:3128")
    with pytest.raises(ValueError), open_browser(s):
        pass


def test_add_session_cookies_copies_the_saved_session(tmp_path):
    from edu_by import session as sess
    from edu_by.browser import add_session_cookies

    s = make(tmp_path)
    sess.save_cookies(
        s,
        [
            {
                "name": "ASP.NET_SessionId",
                "value": "fake1234",
                "domain": s.site_host,
                "path": "/",
                "expires": -1,
                "secure": True,
                "httpOnly": True,
            },
        ],
    )

    class Ctx:
        added: list[dict] = []

        def add_cookies(self, cookies):
            self.added += cookies

    ctx = Ctx()
    assert add_session_cookies(ctx, s) == 1
    (c,) = ctx.added
    assert c["name"] == "ASP.NET_SessionId" and c["domain"] == s.site_host
    assert "expires" not in c and c["httpOnly"] is True  # session cookie stays a session cookie


def test_direct_proxy_refuses_non_edu_by():
    async def scenario():
        proxy = await direct_proxy.serve("127.0.0.1", 0, "lo")
        port = proxy.sockets[0].getsockname()[1]
        for req in (
            b"CONNECT api.anthropic.com:443 HTTP/1.1\r\n\r\n",
            b"GET http://github.com/ HTTP/1.1\r\nHost: github.com\r\n\r\n",
        ):
            r, w = await asyncio.open_connection("127.0.0.1", port)
            w.write(req)
            assert b"403" in await r.read(4096)
            w.close()
        proxy.close()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("host", "ok"),
    [
        ("wp.brest-region.edu.by", True),
        ("EDU.BY.", True),
        ("notedu.by", False),
        ("edu.by.evil.com", False),
    ],
)
def test_direct_proxy_allowlist(host, ok):
    assert direct_proxy.is_allowed_host(host) is ok


# ---------- har ----------


def test_har_sanitize_removes_secrets(tmp_path):
    from edu_by import har

    raw = {
        "log": {
            "entries": [
                {
                    "request": {
                        "method": "POST",
                        "url": "https://wp.brest-region.edu.by/login.aspx?ReturnUrl=x&token=SECRET1",
                        "headers": [{"name": "Cookie", "value": "ASP.NET_SessionId=SECRET2"}],
                        "cookies": [{"name": "ASP.NET_SessionId", "value": "SECRET2"}],
                        "queryString": [{"name": "token", "value": "SECRET1"}],
                        "postData": {
                            "mimeType": "application/x-www-form-urlencoded",
                            "text": "login=teacher&password=SECRET3&captcha=SECRET4&__VIEWSTATE=SECRET5",
                            "params": [{"name": "password", "value": "SECRET3"}],
                        },
                    },
                    "response": {
                        "status": 302,
                        "headers": [{"name": "Set-Cookie", "value": ".ASPXAUTH=SECRET6"}],
                        "cookies": [{"name": ".ASPXAUTH", "value": "SECRET6"}],
                        "content": {
                            "mimeType": "text/html",
                            "text": '<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="SECRET7" />'
                            "|20|hiddenField|__EVENTVALIDATION|SECRET8|",
                        },
                    },
                }
            ]
        }
    }
    src = tmp_path / "x.har"
    src.write_text(json.dumps(raw))
    dst = tmp_path / "x.sanitized.har"
    assert har.sanitize(src, dst) == 1
    out = dst.read_text()
    for i in range(1, 9):
        assert f"SECRET{i}" not in out, i
    assert "login=teacher" in out and "ReturnUrl=x" in out
    assert oct(dst.stat().st_mode & 0o777) == "0o600"
    lines = har.summarize(dst)
    assert len(lines) == 1 and "fields=login,password,captcha,__VIEWSTATE" in lines[0]


def test_har_keeps_cookie_names():
    from edu_by import har

    hs = har._headers(
        [
            {"name": "Cookie", "value": "ASP.NET_SessionId=abc; .ASPXAUTH=def"},
            {"name": "set-cookie", "value": "a=1; path=/; HttpOnly\nb=2; secure"},
        ]
    )
    assert hs[0]["value"] == "ASP.NET_SessionId=<redacted>; .ASPXAUTH=<redacted>"
    assert hs[1]["value"] == "a=<redacted>; path=/; HttpOnly\nb=<redacted>; secure"


# ---------- webforms ----------


def test_parse_form_and_delta():
    from edu_by.webforms import parse_delta, parse_form

    f = parse_form(
        '<input type="hidden" name="__VIEWSTATE" value="vs"><input type="checkbox" name="c1" checked>'
        '<input type="checkbox" name="c2"><input type="submit" name="b" value="x">'
        '<select name="s"><option value="1">a</option><option value="2" selected>b</option></select>'
        '<select name="s2"><option value="9">z</option></select><textarea name="t">hi &amp; bye</textarea>'
    )
    assert f == {"__VIEWSTATE": "vs", "c1": "on", "s": "2", "s2": "9", "t": "hi & bye"}
    recs = parse_delta("1|#||4|5|updatePanel|p1|ab|cd|2|hiddenField|__VIEWSTATE|xy|")
    assert [(r.type, r.id, r.content) for r in recs] == [
        ("#", "", "4"),
        ("updatePanel", "p1", "ab|cd"),
        ("hiddenField", "__VIEWSTATE", "xy"),
    ]


def test_delta_lengths_count_utf16_units():
    from edu_by.webforms import DeltaRecord, parse_delta

    assert parse_delta("6|updatePanel|p1|📆я|🥇|2|hiddenField|state|ok|") == [
        DeltaRecord("updatePanel", "p1", "📆я|🥇"),
        DeltaRecord("hiddenField", "state", "ok"),
    ]


def test_har_redacts_guid_session_everywhere():
    from edu_by import har

    g = "00000000-1111-2222-3333-444444444444"
    e = har.sanitize_entry(
        {
            "request": {
                "url": f"https://x.edu.by/R.aspx?guid=Head&gs={g}",
                "headers": [{"name": "Referer", "value": f"https://x.edu.by/R.aspx?gs={g}"}],
                "queryString": [{"name": "gs", "value": g}],
            },
            "response": {
                "headers": [],
                "content": {
                    "mimeType": "text/html",
                    "text": f'<input name="ctl00$GuidSession" id="GuidSession" value="{g}" /><a href="/R.aspx?guid=1&amp;gs={g}">',
                },
            },
        }
    )
    assert g not in json.dumps(e)


def test_password_is_secret(tmp_path):
    s = make(tmp_path, password="hunter2", username="u", site="s.edu.by")
    assert "hunter2" not in repr(s) and "hunter2" not in str(s.model_dump())
    assert s.password.get_secret_value() == "hunter2"
