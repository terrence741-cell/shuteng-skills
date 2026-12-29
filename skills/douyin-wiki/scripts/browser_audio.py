"""Read one selected, playable Douyin page with Chrome, prepare local mono audio."""

from pathlib import Path
import re
import shutil
import ssl
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from wiki import Problem, check


def allowed(url, domain):
    if not isinstance(url, str) or re.search(r"[\s\\\x00-\x1f]", url):
        return False
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        return (
            parsed.scheme == "https"
            and parsed.port in (None, 443)
            and parsed.username is None
            and parsed.password is None
            and bool(re.fullmatch(r"[a-z0-9.-]+", host))
            and (host == domain or host.endswith("." + domain))
        )
    except ValueError:
        return False


def login(profile):
    """Use only the named macOS Chrome profile's main cookie store, never scan others."""
    from yt_dlp.cookies import extract_cookies_from_browser

    check(re.fullmatch(r"Default|Profile [0-9]+", profile), "请核实 Chrome 配置名")
    folder = Path.home() / "Library/Application Support/Google/Chrome" / profile
    db = next((p for p in (folder / "Cookies", folder / "Network/Cookies") if p.is_file()), None)
    check(
        db
        and not db.is_symlink()
        and db.resolve().parent in (folder.resolve(), (folder / "Network").resolve()),
        "未找到该 Chrome 配置的主登录库",
    )

    class Quiet:
        def debug(self, *args, **kwargs):
            pass

        info = warning = error = debug

    cookies = []
    try:
        with tempfile.TemporaryDirectory(prefix="dy-profile-") as tmp:
            (Path(tmp) / "Cookies").symlink_to(db)
            jar = extract_cookies_from_browser("chrome", profile=tmp, logger=Quiet())
            try:
                for c in jar:
                    domain = (c.domain or "").lower()
                    if not re.fullmatch(r"\.?(?:[a-z0-9-]+\.)*douyin\.com", domain):
                        continue
                    if not c.value or c.is_expired():
                        continue
                    cookies.append(
                        dict(
                            name=c.name,
                            value=c.value,
                            domain=domain,
                            path=c.path or "/",
                            secure=True,
                        )
                    )
            finally:
                jar.clear()
    except Exception:
        raise Problem("无法读取已确认的 Chrome 登录态，请检查本机权限") from None
    check(cookies, "请先在该 Chrome 配置登录抖音")
    return cookies


def permit_request(kind, url, navigation):
    if kind == "media" or allowed(url, "douyinvod.com"):
        return False
    return not navigation or allowed(url, "douyin.com")


def page_detail(key, profile):
    from playwright.sync_api import sync_playwright

    check(re.fullmatch(r"[0-9]{5,24}", key), "需要数字作品编号")
    cookies = login(profile)
    found = {}

    def observe(response):
        if found or not allowed(response.url, "douyin.com"):
            return
        if urlsplit(response.url).path.rstrip("/") != "/aweme/v1/web/aweme/detail":
            return
        if response.status in (401, 403, 429):
            found["denied"] = response.status
            return
        if response.status != 200:
            return
        try:
            data = response.json()
            detail = data.get("aweme_detail") or {}
            if str(detail.get("aweme_id")) == key:
                found["detail"] = detail
        except Exception:
            return

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel="chrome",
            headless=True,
            args=["--mute-audio", "--autoplay-policy=user-gesture-required"],
        )
        try:
            context = browser.new_context(
                locale="zh-CN", accept_downloads=False, service_workers="block"
            )

            def limit_request(route):
                r = route.request
                if permit_request(r.resource_type, r.url, r.is_navigation_request()):
                    route.continue_()
                else:
                    route.abort()

            context.route("**/*", limit_request)
            context.add_cookies(cookies)
            cookies.clear()
            page = context.new_page()
            page.on("response", observe)
            response = page.goto(
                "https://www.douyin.com/video/" + key, wait_until="domcontentloaded", timeout=45000
            )
            check(
                response and response.ok and allowed(page.url, "douyin.com"),
                "作品页面不可用，请在浏览器自行核对授权",
            )
            end = time.monotonic() + 30
            while not found and time.monotonic() < end:
                page.wait_for_timeout(300)
            if "denied" in found:
                raise Problem("浏览器作品请求返回 HTTP " + str(found["denied"]) + "，已停止")
            check(
                allowed(page.url, "douyin.com") and "detail" in found,
                "没有取得指定作品详情，请在本人浏览器核对播放权限或验证提示",
            )
            return found["detail"]
        finally:
            browser.close()


def select(detail, key, remaining):
    check(str(detail.get("aweme_id")) == key, "浏览器返回其他作品")
    check(not detail.get("images") and not detail.get("is_prohibited"), "不是可用的视频作品")
    video = detail.get("video") or {}
    check(not video.get("subtitle_infos"), "已有字幕标记，请先核对字幕")
    ms = video.get("duration")
    check(type(ms) in (int, float) and 0 < ms < 1e12, "作品时长未知")
    check(ms <= remaining * 1000, f"作品 {ms/1000:.2f} 秒，超出本批授权时长")
    urls = []
    for item in video.get("bit_rate_audio") or []:
        tracks = (item.get("audio_meta") or {}).get("url_list") or {}
        if isinstance(tracks, dict):
            urls.extend([tracks.get("main_url"), tracks.get("backup_url")])
    for addr in [
        video.get("play_addr"),
        video.get("play_addr_h264"),
        *[r.get("play_addr") for r in video.get("bit_rate") or []],
    ]:
        urls.extend((addr or {}).get("url_list") or [])
    candidates = list(dict.fromkeys(x for x in urls if allowed(x, "douyinvod.com")))
    check(candidates, "没有受支持的 HTTPS 媒体地址，已停止")
    return ms / 1000, candidates


class MediaRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check(allowed(newurl, "douyinvod.com"), "媒体重定向目标不在允许范围内")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url, path):
    check(allowed(url, "douyinvod.com"), "媒体地址不受支持")
    try:
        import certifi
    except ImportError:
        raise Problem("转写环境缺少 certifi 证书包") from None
    # Separate from Chrome. No login data, redirects are checked and TLS is verified.
    context = ssl.create_default_context(cafile=certifi.where())
    context.keylog_filename = None
    client = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=context), MediaRedirect()
    )
    req = urllib.request.Request(url, headers={"Referer": "https://www.douyin.com/"})
    try:
        with client.open(req, timeout=45) as response, path.open("wb") as out:
            end = time.monotonic() + 300
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                check(
                    time.monotonic() < end and out.tell() + len(chunk) <= 512 * 1024**2,
                    "媒体超时或超过 512 MiB",
                )
                out.write(chunk)
    except urllib.error.HTTPError as exc:
        raise Problem(f"媒体请求返回 HTTP {exc.code}，已停止") from None
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, ssl.SSLCertVerificationError):
            raise Problem("媒体站点的 HTTPS 证书校验失败，已停止") from None
        raise Problem("连接媒体站点失败，请核实网络") from None
    except OSError:
        raise Problem("媒体传输或写入临时文件失败") from None


def prepare(key, profile, remaining, root):
    from sync import audio_seconds

    check(shutil.which("ffmpeg") and shutil.which("ffprobe"), "需要 FFmpeg 与 ffprobe")
    try:
        duration, urls = select(page_detail(key, profile), key, remaining)
    except Problem:
        raise
    except ImportError:
        raise Problem("缺少 Playwright 或 yt-dlp，请使用转写环境运行") from None
    except Exception:
        raise Problem("Chrome 页面读取失败，核对登录状态、依赖和网络") from None
    media = root / "media.mp4"
    audio = root / "audio.wav"
    for url in urls[:3]:
        download(url, media)
        result = subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-y",
                "-protocol_whitelist",
                "file",
                "-f",
                "mov",
                "-i",
                str(media),
                "-map",
                "0:a:0",
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-t",
                str(remaining + 1),
                str(audio),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=180,
        )
        if result.returncode:
            continue
        actual = audio_seconds(audio)
        check(0 < actual <= remaining and abs(actual - duration) < 2, "音轨长度超限或不完整")
        return audio, actual
    raise Problem("未能提取可用音轨")
