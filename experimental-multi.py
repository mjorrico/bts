import asyncio
import itertools
import os
import sys
import random
from dotenv import load_dotenv
from playwright.async_api import Error, async_playwright


def build_targets():
    load_dotenv()
    targets = []
    for label, var in (("Day1", "DAYONE"), ("Day2", "DAYTWO"), ("Day3", "DAYTHREE")):
        url = os.environ.get(var, "").strip()
        if not url:
            print(f"Error: environment variable {var} is not set in .env")
            sys.exit(1)
        targets.append((label, url))
    return targets


TARGETS = build_targets()

LAUNCH_DELAY = 10

BROWSER_ARGS = [
    "--disable-blink-features=AutomationControlled",
    "--disable-infobars",
    # Fewer processes per page, but weaker isolation between sites:
    # don't enter card details in these windows.
    "--disable-site-isolation-trials",
]

PROFILES = [
    {
        "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "platform": "Win32",
        "sec_ch_platform": '"Windows"',
        "sec_ch_ua": '"Not/A)Brand";v="8", "Chromium";v="126", "Google Chrome";v="126"',
    },
    {
        "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        "platform": "Win32",
        "sec_ch_platform": '"Windows"',
        "sec_ch_ua": '"Not/A)Brand";v="8", "Chromium";v="125", "Google Chrome";v="125"',
    },
    {
        "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "platform": "Win32",
        "sec_ch_platform": '"Windows"',
        "sec_ch_ua": '"Not/A)Brand";v="8", "Chromium";v="124", "Google Chrome";v="124"',
    },
    {
        "user_agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "platform": "MacIntel",
        "sec_ch_platform": '"macOS"',
        "sec_ch_ua": '"Not/A)Brand";v="8", "Chromium";v="126", "Google Chrome";v="126"',
    },
    {
        "user_agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        "platform": "MacIntel",
        "sec_ch_platform": '"macOS"',
        "sec_ch_ua": '"Not/A)Brand";v="8", "Chromium";v="125", "Google Chrome";v="125"',
    },
    {
        "user_agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 13_6) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "platform": "MacIntel",
        "sec_ch_platform": '"macOS"',
        "sec_ch_ua": '"Not/A)Brand";v="8", "Chromium";v="124", "Google Chrome";v="124"',
    },
    {
        "user_agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "platform": "Linux x86_64",
        "sec_ch_platform": '"Linux"',
        "sec_ch_ua": '"Not/A)Brand";v="8", "Chromium";v="126", "Google Chrome";v="126"',
    },
    {
        "user_agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        "platform": "Linux x86_64",
        "sec_ch_platform": '"Linux"',
        "sec_ch_ua": '"Not/A)Brand";v="8", "Chromium";v="125", "Google Chrome";v="125"',
    },
]

VIEWPORTS = [
    {"width": 1440, "height": 900},
    {"width": 1366, "height": 768},
    {"width": 1280, "height": 800},
    {"width": 1024, "height": 768},
]


def close_context_with_last_page(context):
    """Free a context's memory once its last window is closed."""

    async def on_page_close(_page):
        if context.pages:
            return
        try:
            await context.close()
        except Error:
            pass  # the browser is already shutting down

    context.on("page", lambda page: page.on("close", on_page_close))


async def launch_one(browser, idx, label, url, prof, vp, dpr):
    headers = {
        "sec-ch-ua": prof["sec_ch_ua"],
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": prof["sec_ch_platform"],
    }

    context = await browser.new_context(
        user_agent=prof["user_agent"],
        viewport=vp,
        device_scale_factor=dpr,
        extra_http_headers=headers,
    )
    close_context_with_last_page(context)

    spoof_script = f"""Object.defineProperty(navigator, 'webdriver', {{get: () => undefined}});
Object.defineProperty(navigator, 'platform', {{get: () => '{prof["platform"]}'}});
window.chrome = {{ runtime: {{}} }};"""
    await context.add_init_script(spoof_script)

    page = await context.new_page()
    await page.goto(url)

    try:
        queue_el = await page.wait_for_selector("#hlLinkToQueueTicket2", timeout=10000)
        queue_id = (await queue_el.text_content()).strip()
    except Exception:
        queue_id = "N/A"

    chrome_version = prof["user_agent"].split("Chrome/")[1].split(" ")[0]
    print(
        f"{label} | Browser {idx + 1:>3} opened | OS: {prof['sec_ch_platform']:<11} "
        f"| Chrome: {chrome_version:<8} | Res: {vp['width']}x{vp['height']} | Queue: {queue_id}"
    )


def pick_combos(n):
    all_combos = list(itertools.product(PROFILES, VIEWPORTS, [1]))
    random.shuffle(all_combos)
    return all_combos[:n]


async def open_browsers(n):
    max_unique = len(PROFILES) * len(VIEWPORTS)
    if n > max_unique:
        print(
            f"Error: Requested {n} browsers per URL, but only {max_unique} "
            f"unique configurations are available."
        )
        sys.exit(1)

    total = n * len(TARGETS)

    async with async_playwright() as p:
        # One shared browser; each window gets its own isolated context.
        browser = await p.chromium.launch(headless=False, args=BROWSER_ARGS)
        idx = 0

        for label, url in TARGETS:
            for prof, vp, dpr in pick_combos(n):
                await launch_one(browser, idx, label, url, prof, vp, dpr)
                idx += 1

                await asyncio.sleep(LAUNCH_DELAY)

        print(
            f"\nAll {total} browsers ({n} per URL x {len(TARGETS)} URLs) are running. "
            f"Press Ctrl+C to close."
        )

        try:
            while True:
                await asyncio.sleep(1)
        except KeyboardInterrupt:
            print("\nClosing all browsers...")
        finally:
            await browser.close()


def main():
    if len(sys.argv) != 2:
        print("Usage: python experimental-multi.py <N>   (N browsers per URL)")
        sys.exit(1)

    try:
        n = int(sys.argv[1])
    except ValueError:
        print("Error: N must be a positive integer")
        sys.exit(1)

    if n < 1:
        print("Error: N must be at least 1")
        sys.exit(1)

    asyncio.run(open_browsers(n))


if __name__ == "__main__":
    main()
