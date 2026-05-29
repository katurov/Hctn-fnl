import asyncio
from playwright.async_api import async_playwright
import os
import sqlite3

async def test_reply_on_make():
    # 1. Get the topic data from database
    db_path = os.path.abspath("sourcing/sourcing.db")
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    # Let's take the topic 104 as requested or the first processed one from Make
    cursor.execute("SELECT link, proposal FROM topics WHERE id = 104")
    row = cursor.fetchone()
    conn.close()

    if not row:
        print("Error: Topic 104 not found in database.")
        return
    
    target_url, proposal_text = row
    if not proposal_text:
        print("Error: No proposal generated for this topic yet.")
        return

    print(f"Target URL: {target_url}")
    print(f"Proposal length: {len(proposal_text)} chars")

    async with async_playwright() as p:
        # Use the Make-specific profile
        user_data_dir = os.path.abspath("sourcing/make/chrome_profile")
        
        print("Launching browser...")
        context = await p.chromium.launch_persistent_context(
            user_data_dir,
            headless=True, # Headless for automated test
            channel="chrome",
            viewport={'width': 1280, 'height': 1000}
        )
        
        page = await context.new_page()
        
        # 2. Open the topic
        print(f"Opening topic: {target_url}")
        try:
            await page.goto(target_url, wait_until="domcontentloaded", timeout=60000)
        except Exception as e:
            print(f"Warning: Page load timed out or had issues: {e}")
            
        await asyncio.sleep(10) # Heavy sleep for Discourse hydration and dynamic elements

        # Check for Login requirement
        login_btn = await page.query_selector(".login-button, #signin-button, .btn-primary:has-text('Log In')")
        if not login_btn:
            # Try finding by text more broadly
            try:
                loc = page.get_by_role("button", name="Log In").first
                if await loc.is_visible():
                    login_btn = loc
            except:
                login_btn = None

        if login_btn:
            print("Login button detected. Attempting to log in...")
            await login_btn.click()
            await asyncio.sleep(5)
            
            # Step 2: Choose 'Make' login provider (first one usually)
            # According to user: "нажимаю, выбираю как Make (первую)"
            make_auth_btn = await page.query_selector(".btn-social.make, .btn-social:first-child")
            if make_auth_btn:
                print("Selecting 'Make' login provider...")
                await make_auth_btn.click()
                await asyncio.sleep(8) # Wait for redirect and potential autofill login
                
                # Check if we are on a login form with a submit button
                # The user says "нажимаю кнопку и вхожу" - likely a final 'Log In' or 'Sign In' button
                final_login_btn = await page.query_selector("#signin-button, button[type='submit'], .btn-primary:has-text('Log In')")
                if final_login_btn:
                    print("Clicking final Sign In button...")
                    await final_login_btn.click()
                    await asyncio.sleep(10) # Wait for auth to complete and redirect back
                
            # Verify if login succeeded
            if await page.query_selector(".login-button") or await page.get_by_text("Log In").first.is_visible():
                print("ERROR: Automatic login failed. Manual intervention needed via launch_browser.py")
                await context.close()
                return
            else:
                print("Login successful (detected by absence of login button).")
        
        # 3. Find and click the Reply button
        # Discourse usually has multiple reply buttons. 
        # The main one is often at the bottom or attached to the first post.
        print("Looking for 'Reply' button...")
        
        # Selectors for Discourse reply buttons
        reply_selectors = [
            "button.create.btn-primary", # Main reply button at bottom
            "button.reply.control",       # Reply button on posts
            ".topic-footer-main-buttons button.create"
        ]
        
        reply_btn = None
        for selector in reply_selectors:
            try:
                reply_btn = await page.wait_for_selector(selector, timeout=10000)
                if reply_btn and await reply_btn.is_visible():
                    print(f"Found Reply button with selector: {selector}")
                    break
            except:
                continue
        
        if not reply_btn:
            # Try by text as fallback
            try:
                # get_by_role returns a locator, we should not await the call itself
                loc = page.get_by_role("button", name="Reply").first
                if await loc.is_visible():
                    reply_btn = loc
                    print("Found Reply button using get_by_role")
            except:
                pass
            
        if reply_btn:
            print("Clicking Reply button...")
            # Ensure the button is scrolled into view and clickable
            await reply_btn.scroll_into_view_if_needed()
            await reply_btn.click()
            print("Button clicked. Waiting for composer (10s)...")
            await asyncio.sleep(10) # Heavy wait for animation and JS
        else:
            print("FAILED to find Reply button. Saving debug screenshot.")
            await page.screenshot(path="sourcing/make/reply_error_debug.png")
            # Log the HTML for analysis
            with open("sourcing/make/reply_error_page.html", "w") as f:
                f.write(await page.content())
            await context.close()
            return

        # 4. Find the composer textarea and fill it
        print("Looking for composer area...")
        # Discourse uses a textarea for the composer
        composer_selectors = [
            "#reply-control textarea.d-editor-input",
            "textarea.d-editor-input",
            "#reply-control textarea",
            ".d-editor-input",
            ".reply-area textarea"
        ]
        
        composer = None
        for selector in composer_selectors:
            try:
                composer = await page.wait_for_selector(selector, timeout=10000)
                if composer and await composer.is_visible():
                    print(f"Found composer with selector: {selector}")
                    break
            except:
                continue
        
        try:
            if composer:
                print("Filling composer with proposal text...")
                # We use fill() for the text
                await composer.click() # Ensure focus
                await composer.fill(proposal_text)
                await asyncio.sleep(2)
                
                # Take a screenshot of the filled form
                screenshot_path = os.path.abspath("sourcing/make/reply_test_screenshot.png")
                # Focus the composer area to make sure it's visible in screenshot
                await page.screenshot(path=screenshot_path)
                print(f"Screenshot saved to: {screenshot_path}")
                print("SUCCESS: Reply form filled and captured.")
            else:
                print("FAILED to find composer textarea. Saving debug source.")
                with open("sourcing/make/composer_error_page.html", "w") as f:
                    f.write(await page.content())
                await page.screenshot(path="sourcing/make/composer_error_debug.png")
        except Exception as e:
            print(f"Error while filling composer: {e}")
            await page.screenshot(path="sourcing/make/composer_error_debug.png")

        # 5. Clean up
        await context.close()

if __name__ == "__main__":
    asyncio.run(test_reply_on_make())
