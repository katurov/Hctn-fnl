import asyncio
import os
import logging
from playwright.async_api import async_playwright

logger = logging.getLogger(__name__)

class Responder:
    def __init__(self, headless=True):
        self.headless = headless
        self.base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.screenshots_dir = os.path.join(self.base_dir, "screenshots")
        os.makedirs(self.screenshots_dir, exist_ok=True)

    async def reply_make(self, topic_id, target_url, text, dry_run=True):
        """Replies to a Make.com (Discourse) topic."""
        user_data_dir = os.path.join(self.base_dir, "make", "chrome_profile")
        screenshot_path = os.path.join(self.screenshots_dir, f"{topic_id}.png")
        
        logger.info(f"[{'DRY-RUN' if dry_run else 'ACTION'}] Replying to Make topic: {target_url}")
        
        if dry_run:
            print("\n" + "="*50)
            print(f"PLATFORM: Make.com | ID: {topic_id}")
            print(f"URL: {target_url}")
            print(f"MESSAGE:\n{text}")
            print("="*50 + "\n")
            return True, None

        async with async_playwright() as p:
            context = await p.chromium.launch_persistent_context(
                user_data_dir, headless=self.headless, channel="chrome"
            )
            page = await context.new_page()
            try:
                await page.goto(target_url, wait_until="domcontentloaded", timeout=60000)
                # Wait longer for Discourse to hydrate
                await asyncio.sleep(15)
                
                # Selectors for Discourse reply buttons
                reply_selectors = [
                    "button.create.btn-primary", 
                    "button.reply.control",
                    ".topic-footer-main-buttons button.create",
                    "footer.topic-footer button.create"
                ]
                
                reply_btn = None
                for selector in reply_selectors:
                    try:
                        reply_btn = await page.wait_for_selector(selector, timeout=10000)
                        if reply_btn and await reply_btn.is_visible():
                            logger.info(f"Found Reply button with selector: {selector}")
                            break
                    except:
                        continue

                if not reply_btn:
                    raise Exception("Could not find Reply button")

                await reply_btn.scroll_into_view_if_needed()
                await reply_btn.click()
                logger.info("Clicked Reply button. Waiting for composer...")
                await asyncio.sleep(8)
                
                # Composer selectors
                composer_selectors = [
                    "textarea.d-editor-input",
                    "#reply-control textarea",
                    ".d-editor-input"
                ]
                
                composer = None
                for selector in composer_selectors:
                    try:
                        composer = await page.wait_for_selector(selector, timeout=10000)
                        if composer and await composer.is_visible():
                            logger.info(f"Found composer with selector: {selector}")
                            break
                    except:
                        continue

                if not composer:
                    raise Exception("Could not find composer textarea")

                await composer.fill(text)
                await asyncio.sleep(2)
                
                # Take screenshot of the filled form
                await page.screenshot(path=screenshot_path)
                logger.info(f"Form filled. Screenshot saved: {screenshot_path}")
                return True, screenshot_path
            except Exception as e:
                logger.error(f"Error in Make responder for ID {topic_id}: {e}")
                return False, None
            finally:
                await context.close()

    async def pm_zapier(self, topic_id, target_url, text, dry_run=True):
        """Sends a PM on Zapier Community."""
        user_data_dir = os.path.join(self.base_dir, "zapier", "chrome_profile")
        screenshot_path = os.path.join(self.screenshots_dir, f"{topic_id}.png")
        logger.info(f"[{'DRY-RUN' if dry_run else 'ACTION'}] Sending PM on Zapier for topic: {target_url}")

        if dry_run:
            print("\n" + "="*50)
            print(f"PLATFORM: Zapier (PM) | ID: {topic_id}")
            print(f"URL: {target_url}")
            print(f"MESSAGE:\n{text}")
            print("="*50 + "\n")
            return True, None

        async with async_playwright() as p:
            context = await p.chromium.launch_persistent_context(
                user_data_dir, headless=self.headless, channel="chrome"
            )
            page = await context.new_page()
            try:
                # 1. Go to topic
                await page.goto(target_url, wait_until="domcontentloaded", timeout=60000)
                await asyncio.sleep(5)
                
                # 2. Find and click author link to go to profile
                # Common Zapier staff/user link selector
                author_link = await page.wait_for_selector(".qa-username, a.user-link", timeout=15000)
                await author_link.click()
                await page.wait_for_load_state("domcontentloaded")
                await asyncio.sleep(5)
                
                # 3. Find 'Message' button on profile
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
                        send_msg_btn = await page.wait_for_selector(selector, timeout=10000)
                        if send_msg_btn:
                            break
                    except:
                        continue
                
                if not send_msg_btn:
                    raise Exception("Could not find 'Message' button on profile")
                
                await send_msg_btn.click()
                await asyncio.sleep(8)
                
                # 4. Fill PM form (often uses CKEditor iframe)
                content_selectors = [
                    "textarea#post_content",
                    "iframe[title*='Rich Text Editor']",
                    ".cke_wysiwyg_frame"
                ]
                
                content_field = None
                for selector in content_selectors:
                    try:
                        content_field = await page.wait_for_selector(selector, timeout=10000)
                        if content_field:
                            break
                    except:
                        continue
                
                if not content_field:
                    raise Exception("Could not find message content field")

                tag_name = await content_field.evaluate("el => el.tagName")
                if tag_name == "IFRAME":
                    frame = await content_field.content_frame()
                    body = await frame.wait_for_selector("body")
                    await body.fill(text)
                else:
                    await content_field.fill(text)
                
                await asyncio.sleep(2)
                await page.screenshot(path=screenshot_path)
                logger.info(f"PM form filled. Screenshot saved: {screenshot_path}")
                return True, screenshot_path

            except Exception as e:
                logger.error(f"Error in Zapier responder for ID {topic_id}: {e}")
                return False, None
            finally:
                await context.close()

    async def reply_activepieces(self, topic_id, target_url, text, dry_run=True):
        """Replies to an Activepieces Community (Discourse) topic."""
        user_data_dir = os.path.join(self.base_dir, "activepieces", "chrome_profile")
        screenshot_path = os.path.join(self.screenshots_dir, f"{topic_id}.png")
        logger.info(f"[{'DRY-RUN' if dry_run else 'ACTION'}] Replying to Activepieces topic: {target_url}")

        if dry_run:
            print("\n" + "="*50)
            print(f"PLATFORM: Activepieces | ID: {topic_id}")
            print(f"URL: {target_url}")
            print(f"MESSAGE:\n{text}")
            print("="*50 + "\n")
            return True, None

        async with async_playwright() as p:
            context = await p.chromium.launch_persistent_context(
                user_data_dir, headless=self.headless, channel="chrome"
            )
            page = await context.new_page()
            try:
                await page.goto(target_url, wait_until="domcontentloaded", timeout=60000)
                await asyncio.sleep(15)
                
                reply_selectors = [
                    "button.create.btn-primary", 
                    "button.reply.control",
                    ".topic-footer-main-buttons button.create",
                    "footer.topic-footer button.create"
                ]
                reply_btn = None
                for selector in reply_selectors:
                    try:
                        reply_btn = await page.wait_for_selector(selector, timeout=10000)
                        if reply_btn and await reply_btn.is_visible(): break
                    except: continue

                if not reply_btn: raise Exception("Could not find Reply button")
                await reply_btn.scroll_into_view_if_needed()
                await reply_btn.click()
                logger.info("Clicked Reply button. Waiting for composer...")
                await asyncio.sleep(8)
                
                composer_selectors = ["textarea.d-editor-input", "#reply-control textarea", ".d-editor-input"]
                composer = None
                for selector in composer_selectors:
                    try:
                        composer = await page.wait_for_selector(selector, timeout=10000)
                        if composer and await composer.is_visible(): break
                    except: continue

                if not composer: raise Exception("Could not find composer textarea")
                await composer.fill(text)
                await asyncio.sleep(2)
                await page.screenshot(path=screenshot_path)
                logger.info(f"Form filled. Screenshot saved: {screenshot_path}")
                return True, screenshot_path
            except Exception as e:
                logger.error(f"Error in Activepieces responder: {e}")
                return False, None
            finally:
                await context.close()
