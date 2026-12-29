"""Optional local UI test: pip install playwright; python -m playwright install chromium."""
import os
import tempfile
import threading
import time
from pathlib import Path
import uvicorn
from playwright.sync_api import sync_playwright, expect

def assert_image_loaded(page):
    img=page.locator("#norbert-image")
    for _ in range(50):
        if img.evaluate("(img) => img.complete && img.naturalWidth > 0"):
            return
        time.sleep(.1)
    raise AssertionError("Norbert's selected image did not load")

def main():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["PBR_DATA_DIR"]=tmp
        from pbr.app import create_app
        app=create_app(tmp)
        app.state.store.create_user("demo@example.test","Test password valid 123","owner")
        port=8766
        server=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,log_level="warning"))
        thread=threading.Thread(target=server.run,daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started: break
                time.sleep(.1)
            if not server.started: raise RuntimeError("Test server could not start")
            with sync_playwright() as p:
                args={}
                if os.getenv("PBR_BROWSER_EXECUTABLE"):
                    args["executable_path"]=os.environ["PBR_BROWSER_EXECUTABLE"]
                # Only the isolated development browser used in Linux test environments.
                browser=p.chromium.launch(headless=True,**args)
                page=browser.new_page(viewport={"width":1440,"height":900},accept_downloads=True)
                errors=[]
                page.on("pageerror",lambda err:errors.append(str(err)))
                page.on("dialog",lambda dialog:dialog.accept())
                page.goto(f"http://127.0.0.1:{port}/")
                page.locator('[name="email"]').fill("demo@example.test")
                page.locator('[name="password"]').fill("Test password valid 123")
                page.get_by_role("button",name="Enter your private studio").click()
                expect(page.locator("#view-vault")).to_be_visible()
                expect(page.locator(".empty")).to_be_visible()
                expect(page.locator(".brand-logo")).to_be_visible()
                expect(page.locator(".hero-banner")).to_be_visible()
                for selector in (".brand-logo", ".hero-banner"):
                    img=page.locator(selector)
                    for _ in range(50):
                        if img.evaluate("(img) => img.complete && img.naturalWidth > 0"):
                            break
                        time.sleep(.1)
                    else:
                        raise AssertionError("Brand asset did not load: "+selector)
                expect(page.get_by_role("button",name="Upload manuscript")).to_be_enabled()
                # Navigation is usable even before choosing a manuscript.
                for view,label in [("editor","Manuscript"),("format","Page layout"),("dialogue","Dialogue & bulk edits"),("history","Draft history"),("export","Preview & export")]:
                    btn=page.locator(f'[data-view="{view}"]')
                    expect(btn).to_be_enabled()
                    btn.click()
                    expect(page.locator("#book-picker-heading")).to_contain_text(label)
                    expect(page.locator("#view-vault")).to_be_visible()
                page.locator("#book-picker-cancel").click()
                expect(page.locator("#book-picker-notice")).to_be_hidden()
                page.locator('[data-view="format"]').click()
                expect(page.locator("#book-picker-heading")).to_contain_text("Page layout")
                expect(page.locator("#norbert-panel")).to_be_visible()
                expect(page.locator(".norbert-portrait img")).to_be_visible()
                expect(page.locator("#norbert-skin")).to_have_value("frat")
                expect(page.locator("#norbert-image")).to_have_attribute("src","/static/assets/norbert-frat.png")
                assert_image_loaded(page)
                page.locator("#norbert-skin").select_option("classic")
                expect(page.locator("#norbert-image")).to_have_attribute("src","/static/assets/norbert.png")
                assert_image_loaded(page)
                page.locator("#norbert-skin").select_option("frat")
                assert_image_loaded(page)
                page.locator("#norbert-close").click()
                expect(page.locator("#norbert-panel")).to_be_hidden()
                page.locator("#norbert-toggle").click()
                expect(page.locator("#norbert-panel")).to_be_visible()
                page.locator("#norbert-motion").uncheck()
                expect(page.locator("#norbert-panel")).to_have_class("norbert-panel motion-off")
                page.locator("#norbert-motion").check()
                if os.environ.get("PBR_SCREENSHOT_DIR"):
                    page.screenshot(path=str(Path(os.environ["PBR_SCREENSHOT_DIR"])/"pbr-vault.png"))
                page.get_by_role("button",name="Try a practice book").click()
                expect(page.locator("#view-format")).to_be_visible()
                expect(page.locator("#active-book")).to_be_visible()
                page.locator('[data-view="editor"]').click()
                expect(page.locator("#view-editor")).to_be_visible()
                assert "Chapter 1" in page.locator("#manuscript").input_value()
                original_text=page.locator("#manuscript").input_value()
                page.locator("#norbert-question").fill("How many words?")
                page.locator("#norbert-question").press("Enter")
                expect(page.locator("#norbert-chat")).to_contain_text("The current manuscript has")
                page.locator('[data-norbert-task="format"]').click()
                expect(page.locator("#norbert-chat")).to_contain_text("inside and outside margins")
                page.get_by_role("button",name="Open page layout",exact=True).click()
                expect(page.locator("#view-format")).to_be_visible()
                assert page.locator("#manuscript").input_value()==original_text
                page.locator('[data-view="editor"]').click()
                page.locator("#book-title").fill("The Library")
                page.get_by_role("button",name="Save my work").click()
                expect(page.locator("#save-status")).to_contain_text("Saved")
                page.locator('[data-view="format"]').click()
                page.locator("#inside").fill("1.10")
                page.locator("#outside").fill("0.65")
                page.locator("#apply-format").click()
                expect(page.locator("#pdf-preview")).to_be_visible(timeout=30000)
                with page.expect_download() as dl:
                    page.locator("#download-docx").click()
                assert dl.value.suggested_filename.endswith(".docx")
                page.locator('[data-view="dialogue"]').click()
                page.locator("#dialogue-preview").click()
                assert page.locator("#after-dialogue").input_value()!=page.locator("#before-dialogue").input_value()
                page.locator("#dialogue-apply").click()
                expect(page.locator("#view-editor")).to_be_visible()
                page.locator("#save-now").click()
                expect(page.locator("#save-status")).to_contain_text("Saved")
                page.locator('[data-view="history"]').click()
                expect(page.locator(".revision-row").first).to_be_visible()
                page.locator('[data-view="vault"]').click()
                expect(page.locator(".project-card").first).to_be_visible()
                # Refresh drops the in-memory book; clicking a tool should
                # open the only existing manuscript immediately.
                page.reload()
                expect(page.locator(".project-card").first).to_be_visible()
                page.locator('[data-view="dialogue"]').click()
                expect(page.locator("#view-dialogue")).to_be_visible()
                expect(page.locator("#active-book")).to_have_text("The Library")
                # With more than one book, require an explicit choice.
                page.locator('[data-view="vault"]').click()
                page.get_by_role("button",name="Try a practice book").click()
                expect(page.locator("#view-editor")).to_be_visible()
                page.reload()
                expect(page.locator(".project-card")).to_have_count(2)
                page.locator('[data-view="history"]').click()
                expect(page.locator("#book-picker-heading")).to_contain_text("Draft history")
                page.locator(".project-card").filter(has_text="The Library").click()
                expect(page.locator("#view-history")).to_be_visible()
                expect(page.locator("#active-book")).to_have_text("The Library")
                page.locator('[data-view="vault"]').click()
                expect(page.locator(".project-card")).to_have_count(2)
                page.set_viewport_size({"width":390,"height":844})
                expect(page.locator("#norbert-panel")).to_be_visible()
                page.locator("#norbert-close").click()
                expect(page.locator("#norbert-panel")).to_be_hidden()
                if os.environ.get("PBR_SCREENSHOT_DIR"):
                    page.screenshot(path=str(Path(os.environ["PBR_SCREENSHOT_DIR"])/"pbr-mobile.png"))
                assert page.locator("body").evaluate("(el) => el.scrollWidth <= window.innerWidth")
                expect(page.locator(".hero-banner")).to_be_visible()
                page.locator("#logout").click()
                expect(page.locator("#login-screen")).to_be_visible()
                assert page.locator("#manuscript").input_value()==""
                assert "How many words?" not in page.locator("#norbert-chat").text_content()
                assert not errors,errors
                browser.close()
                print("Browser workflow passed: login, sample, edits, layout, PDF request, Word download, dialogue, revisions, Norbert visibility, motion, contextual help and mobile width.")
        finally:
            server.should_exit=True
            thread.join(timeout=5)
if __name__=="__main__":main()
