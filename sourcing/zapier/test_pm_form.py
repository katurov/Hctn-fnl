import asyncio
from playwright.async_api import async_playwright
import os

async def test_pm():
    async with async_playwright() as p:
        user_data_dir = os.path.abspath("sourcing/zapier/chrome_profile")
        context = await p.chromium.launch_persistent_context(
            user_data_dir,
            headless=True, # We can do this headless and just take a screenshot
            channel="chrome"
        )
        
        page = await context.new_page()
        
        # 1. Go to a topic page with a staff member
        url = "https://community.zapier.com/how-do-i-3/about-how-do-i-16471"
        print(f"Opening topic: {url}")
        await page.goto(url, wait_until="domcontentloaded")
        
        # 2. Click on the author's name (rachael.silvano - Zapier Staff)
        print("Waiting for author link...")
        author_link = await page.wait_for_selector("text='rachael.silvano'", timeout=15000)
        print("Clicking on staff author: rachael.silvano")
        await author_link.click()
        await page.wait_for_load_state("domcontentloaded")
        await asyncio.sleep(2) # Extra wait for dynamic UI
        
        # 3. Look for "Send message" button on profile page
        print("Looking for 'Send message' button...")
        await page.screenshot(path=os.path.abspath("sourcing/zapier/profile_debug.png"))
        
        # Broader selector for anything that looks like "Send message"
        pm_selectors = [
            "text='Send message'", 
            ".qa-send-private-message-button", 
            "a[href*='messages/add']",
            "button:has-text('Message')",
            ".button--primary:has-text('Message')"
        ]
        
        send_msg_btn = None
        for selector in pm_selectors:
            try:
                send_msg_btn = await page.wait_for_selector(selector, timeout=5000)
                if send_msg_btn:
                    print(f"Found button with selector: {selector}")
                    break
            except:
                continue
        
        if not send_msg_btn:
            # Last resort: click anything that says "Message" or "Send"
            send_msg_btn = await page.query_selector("a:has-text('Message'), button:has-text('Message')")
            
        if send_msg_btn:
            await send_msg_btn.click()
        else:
            print("FAILED to find Send Message button. Saving page source for analysis.")
            with open("sourcing/zapier/profile_error_source.html", "w") as f:
                f.write(await page.content())
            raise Exception("Send Message button not found")
        
        # 4. Wait for the PM form to appear
        print("Waiting for message form...")
        await asyncio.sleep(5) # Give it time to load modal or page
        await page.screenshot(path=os.path.abspath("sourcing/zapier/pm_interface_debug.png"))
        
        # Check if we are on a new page or a modal
        print(f"Current URL: {page.url}")
        
        # Possible content field selectors for the PM form
        content_selectors = [
            "textarea#post_content",
            "[name='content']",
            ".qa-pm-content",
            "#message_body",
            "iframe[title*='Rich Text Editor']", # CKEditor iframe
            ".cke_wysiwyg_frame"
        ]
        
        content_field = None
        for selector in content_selectors:
            try:
                content_field = await page.wait_for_selector(selector, timeout=5000)
                if content_field:
                    print(f"Found content field with selector: {selector}")
                    break
            except:
                continue
        
        # 5. Fill the form
        if content_field:
            # Handle iframe if the content field is an iframe
            tag_name = await content_field.evaluate("el => el.tagName")
            if tag_name == "IFRAME":
                print("Content field is an IFRAME (CKEditor). Switching to frame...")
                frame = await content_field.content_frame()
                body = await frame.wait_for_selector("body")
                await body.fill("Hello! This is an automated test message to verify if I can fill the PM form via iframe. I have not sent this message.")
            else:
                await content_field.click()
                await content_field.fill("Hello! This is an automated test message to verify if I can fill the PM form. I have not sent this message.")
            print("Message form filled.")
        else:
            print("FAILED to find content field. Saving page source.")
            with open("sourcing/zapier/pm_form_error_source.html", "w") as f:
                f.write(await page.content())
            raise Exception("Content field not found")
        
        # 6. Take a screenshot
        screenshot_path = os.path.abspath("sourcing/zapier/pm_test_screenshot.png")
        await page.screenshot(path=screenshot_path, full_page=False)
        print(f"Screenshot saved to: {screenshot_path}")
        
        await context.close()

if __name__ == "__main__":
    asyncio.run(test_pm())
