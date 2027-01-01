"""Serve docs/ under the /clinic-pocket-huddle/ subpath (like GitHub Pages), drive the app on an iPhone-sized
headless browser, fail on any JS error, check PWA basics (manifest, icons, service worker, offline reload),
and save phone screenshots to images/.

Usage: python scripts/verify_app.py [--chrome /usr/bin/google-chrome]
"""
from __future__ import annotations

import argparse
import functools
import http.server
import json
import shutil
import sys
import tempfile
import threading
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
IMAGES = ROOT / "images"
SUBPATH = "clinic-pocket-huddle"
PHONE = {"viewport": {"width": 390, "height": 844}, "device_scale_factor": 3, "is_mobile": True, "has_touch": True,
         "user_agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"}
TABS = ["today", "yesterday", "trends", "about"]


def serve(port: int) -> tuple[http.server.ThreadingHTTPServer, Path]:
    tmp = Path(tempfile.mkdtemp())
    shutil.copytree(ROOT / "docs", tmp / SUBPATH)  # mimic https://<user>.github.io/<repo>/
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(tmp))
    http.server.SimpleHTTPRequestHandler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, tmp


def combine(paths: list[Path], labels: list[str], out: Path) -> None:
    shots = [Image.open(p).convert("RGB") for p in paths]
    w = 560
    shots = [s.resize((w, round(s.height * w / s.width)), Image.LANCZOS) for s in shots]
    h = max(s.height for s in shots)
    pad, bezel, top = 48, 18, 70
    W = len(shots) * (w + 2 * bezel) + (len(shots) + 1) * pad
    canvas = Image.new("RGB", (W, h + 2 * bezel + top + pad), (236, 242, 241))
    d = ImageDraw.Draw(canvas)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 30)
    except OSError:
        font = ImageFont.load_default()
    for i, (s, lab) in enumerate(zip(shots, labels)):
        x = pad + i * (w + 2 * bezel + pad)
        d.rounded_rectangle([x, top, x + w + 2 * bezel, top + h + 2 * bezel], radius=70, fill=(22, 30, 32))
        m = Image.new("L", s.size, 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, s.width - 1, s.height - 1], radius=54, fill=255)
        canvas.paste(s, (x + bezel, top + bezel), m)
        tw = d.textlength(lab, font=font)
        d.text((x + bezel + (w - tw) / 2, 18), lab, fill=(16, 60, 56), font=font)
    canvas.save(out, optimize=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome", help="Chrome/Chromium executable (default: Playwright's bundled Chromium)")
    ap.add_argument("--port", type=int, default=0, help="0 = any free port")
    args = ap.parse_args()
    srv, tmp = serve(args.port)
    base = f"http://127.0.0.1:{srv.server_address[1]}/{SUBPATH}/"
    errors: list[str] = []
    checks: dict[str, object] = {}
    IMAGES.mkdir(exist_ok=True)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=args.chrome) if args.chrome else p.chromium.launch()
            for scheme in ("light", "dark"):
                ctx = browser.new_context(**PHONE, color_scheme=scheme)
                page = ctx.new_page()
                page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
                page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type in ("error", "warning") else None)
                page.on("requestfailed", lambda r: errors.append(f"requestfailed: {r.url} {r.failure}"))
                page.on("response", lambda r: errors.append(f"HTTP {r.status}: {r.url}") if r.status >= 400 else None)
                page.goto(base + "?clinic=C05", wait_until="networkidle")
                page.wait_for_selector("html[data-ready='1']")
                if scheme == "dark":
                    page.wait_for_selector(".appt")
                    page.screenshot(path=str(IMAGES / "phone_today_dark.png"))
                    ctx.close()
                    continue

                # ---- PWA basics ----
                man_href = page.eval_on_selector("link[rel=manifest]", "e => e.href")
                man = page.evaluate("async h => (await fetch(h)).json()", man_href)
                checks["manifest"] = {k: man.get(k) for k in ("name", "short_name", "start_url", "scope", "display", "theme_color")}
                assert man["display"] == "standalone" and man["start_url"].startswith("./") and man["scope"] == "./"
                sizes = {i["sizes"] for i in man["icons"]}
                assert {"192x192", "512x512"} <= sizes and any(i.get("purpose") == "maskable" for i in man["icons"])
                for href in [i["src"] for i in man["icons"]] + ["icons/apple-touch-icon.png"]:
                    assert page.evaluate("async u => { const r = await fetch(u); await r.blob(); return r.ok; }", base + href), href
                checks["ios_meta"] = page.evaluate("""() => ({
                    capable: document.querySelector('meta[name=apple-mobile-web-app-capable]')?.content,
                    title: document.querySelector('meta[name=apple-mobile-web-app-title]')?.content,
                    touchIcon: !!document.querySelector('link[rel=apple-touch-icon]'),
                    themeColor: !!document.querySelector('meta[name=theme-color]'),
                    viewportFitCover: document.querySelector('meta[name=viewport]').content.includes('viewport-fit=cover')})""")
                assert all(checks["ios_meta"].values())
                sw = page.evaluate("""async () => { const r = await navigator.serviceWorker.ready;
                    return { scope: r.scope, active: !!r.active }; }""")
                page.reload(wait_until="networkidle")
                page.wait_for_selector("html[data-ready='1']")
                sw["controlling"] = page.evaluate("() => !!navigator.serviceWorker.controller")
                sw["scope"] = sw["scope"].split(str(srv.server_address[1]))[-1]
                checks["service_worker"] = sw
                assert sw["active"] and sw["controlling"] and sw["scope"].endswith(f"/{SUBPATH}/")

                # ---- each tab renders ----
                rendered = {}
                for tab in TABS:
                    page.tap(f".tab[data-tab='{tab}']")
                    page.wait_for_timeout(350)
                    sel = {"today": ".appt", "yesterday": ".kpi", "trends": "svg.chart", "about": ".about table"}[tab]
                    n = page.locator(f"#screen-{tab} {sel}").count()
                    assert n > 0, f"{tab}: nothing rendered"
                    assert page.locator(f"#screen-{tab}").is_visible()
                    rendered[tab] = n
                    page.evaluate("window.scrollTo(0, 0)")
                    page.screenshot(path=str(IMAGES / f"phone_{tab}.png"))
                checks["rendered_counts"] = rendered
                assert rendered["yesterday"] == 5 and rendered["trends"] == 6

                # ---- interactions ----
                page.tap(".tab[data-tab='today']")
                page.wait_for_selector("#screen-today .appt")
                page.tap("#screen-today .appt > button")
                assert page.locator(".appt.open .why").is_visible()
                page.tap("#reveal")
                page.wait_for_selector(".outcome")
                page.locator(".appt").first.scroll_into_view_if_needed()
                page.tap("#screen-today .appt > button")
                page.evaluate("document.querySelector('.seg').scrollIntoView({block: 'start'}); window.scrollBy(0, -235)")
                page.wait_for_timeout(200)
                page.screenshot(path=str(IMAGES / "phone_today_detail.png"))
                page.tap(".chip[data-clinic='C01']")
                page.wait_for_timeout(250)
                assert "Harborside" in page.text_content("#clinicName")
                page.tap("#prevDay")
                page.wait_for_timeout(250)
                d1 = page.input_value("#demoDate")
                page.evaluate("""() => { const t = document.querySelector('#main');
                    const mk = (type, x) => new TouchEvent(type, { changedTouches: [new Touch({identifier: 1, target: t, clientX: x, clientY: 400})],
                        touches: type === 'touchstart' ? [new Touch({identifier: 1, target: t, clientX: x, clientY: 400})] : [], bubbles: true });
                    t.dispatchEvent(mk('touchstart', 300)); t.dispatchEvent(mk('touchend', 120)); }""")
                page.wait_for_timeout(250)
                checks["interactions"] = {"chip_switch": "C01", "prev_day": d1, "after_swipe": page.text_content("#clinicName"),
                                          "url": page.url.split(SUBPATH)[1]}
                assert "Maple Grove" in checks["interactions"]["after_swipe"]
                page.tap(".tab[data-tab='trends']")
                page.tap("#c-ns")
                assert "Week of" in page.text_content("#c-ns-tip")

                # ---- a day when one clinic has no sessions still renders cleanly ----
                page.goto(base + "?clinic=C04&date=2025-12-11#today", wait_until="networkidle")
                page.wait_for_selector("#screen-today .empty")
                page.tap(".tab[data-tab='yesterday']")
                page.wait_for_selector("#screen-yesterday .kpi")

                # ---- offline: reload with the network off, served from the service worker ----
                ctx.set_offline(True)
                page.goto(base + "?clinic=C04#yesterday", wait_until="load")
                page.wait_for_selector("#screen-yesterday .kpi", timeout=8000)
                checks["offline_reload"] = {"ok": True, "clinic": page.text_content("#clinicName")}
                ctx.set_offline(False)
                ctx.close()
            browser.close()
    except AssertionError as e:
        errors.append(f"assertion failed: {e}")
    finally:
        srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    errors = [e for e in errors if "net::ERR_INTERNET_DISCONNECTED" not in e]  # expected during the offline test
    if errors:
        print("[verify] FAILED:\n  " + "\n  ".join(errors))
        return 1
    combine([IMAGES / f"phone_{t}.png" for t in TABS], ["Today", "Yesterday", "Trends", "About"], IMAGES / "phone_screens.png")
    (ROOT / "reports" / "app_verification.json").write_text(json.dumps(checks, indent=2) + "\n")
    print("[verify] OK: no JS errors; all 4 tabs render; manifest, icons, iOS meta, service worker and offline reload pass")
    print(json.dumps(checks, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
