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
                page.add_init_script("""Object.defineProperty(window, 'speechSynthesis', {value: {
                    getVoices:()=>[{name:'Mock local voice',lang:'en-US',localService:true},{name:'Remote voice',lang:'en-US',localService:false}],
                    addEventListener:()=>{}, cancel:()=>{}, pause:()=>{}, resume:()=>{},
                    speak:(u)=>setTimeout(()=>u.onend?.(),30)
                }});window.SpeechSynthesisUtterance=class {constructor(text){this.text=text;}};""")
                errors=[]
                page.on("pageerror",lambda err:errors.append(str(err)))
                page.on("dialog",lambda dialog:dialog.accept())
                page.goto(f"http://127.0.0.1:{port}/")
                page.locator('[name="email"]').fill("demo@example.test")
                page.locator('[name="password"]').fill("Test password valid 123")
                page.get_by_role("button",name="Enter your private studio").click()
                expect(page.locator("#view-vault")).to_be_visible()
                expect(page.locator(".empty")).to_be_visible()
                expect(page.locator(".brand-logo")).to_have_count(0)
                expect(page.locator(".hero-banner")).to_be_visible()
                for selector in (".hero-banner",):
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
                expect(page.locator("#page-editor")).to_be_enabled()
                expect(page.locator("#page-total")).to_have_text("of 2")
                expect(page.locator("#chapter-jump option")).to_have_count(3)
                page.locator("#chapter-jump").select_option(index=2)
                expect(page.locator("#page-number")).to_have_value("2")
                page.locator("#chapter-jump").select_option(index=1)
                expect(page.locator("#page-number")).to_have_value("1")
                expect(page.locator("#save-now")).to_be_enabled()
                expect(page.locator(".sidebar #save-now")).to_be_visible()
                original_text=page.locator("#manuscript").input_value()
                first_page=page.locator("#page-editor").input_value()
                page.locator("#page-next").click()
                expect(page.locator("#page-number")).to_have_value("2")
                second_page=page.locator("#page-editor").input_value()
                assert first_page+second_page==original_text
                page.locator("#page-editor").fill(second_page+"A page-only edit 😀\n")
                page.locator("#page-number").fill("1")
                page.locator("#page-go").click()
                assert page.locator("#page-editor").input_value()==first_page
                assert page.locator("#manuscript").input_value()==first_page+second_page+"A page-only edit 😀\n"
                page.locator("#page-editor").press("Control+h")
                expect(page.locator("#find-scope")).to_have_text("Current page only")
                page.locator("#find-text").fill("library")
                page.locator("#replace-text").fill("study")
                page.locator("#replace-all").click()
                assert "study" in page.locator("#page-editor").input_value()
                page.locator("#mode-full").click()
                expect(page.locator("#manuscript")).to_be_visible()
                expect(page.locator("#find-scope")).to_have_text("Whole manuscript")
                assert "A page-only edit 😀" in page.locator("#manuscript").input_value()
                # Make chapter spacing inconsistent, then test Norbert preview.
                draft=page.locator("#manuscript").input_value().replace("Chapter 1: The Golden Hour\n\n","Chapter 1: The Golden Hour\n\n\n\n")
                page.locator("#manuscript").fill(draft)
                page.locator("#norbert-question").fill("make one space after each chapter")
                page.locator("#norbert-question").press("Enter")
                page.get_by_role("button",name="Review chapter spacing",exact=True).click()
                expect(page.locator("#view-dialogue")).to_be_visible()
                expect(page.locator("#dialogue-apply")).to_be_enabled()
                assert page.locator("#manuscript").input_value()==draft
                after=page.locator("#after-dialogue").input_value()
                assert "Chapter 1: The Golden Hour\n\nThe study" in after
                page.locator("#dialogue-apply").click()
                expect(page.locator("#view-editor")).to_be_visible()
                assert page.locator("#manuscript").input_value()==after
                page.locator("#norbert-question").fill('replace "Jules" with "Julian"')
                page.locator("#norbert-question").press("Enter")
                page.get_by_role("button",name="Review bulk replacement",exact=True).click()
                expect(page.locator("#bulk-find")).to_have_value("Jules")
                expect(page.locator("#bulk-replace")).to_have_value("Julian")
                expect(page.locator("#bulk-rows .suggestion-row")).to_have_count(1)
                page.locator("#bulk-select-none").click()
                expect(page.locator("#dialogue-apply")).to_be_disabled()
                page.locator("#bulk-rows input[type=checkbox]").check()
                page.locator("#dialogue-apply").click()
                assert "Julian" in page.locator("#manuscript").input_value()
                page.locator("#find-close").click()
                # Rich text toolbar persists basic emphasis without changing text.
                page.locator("#mode-rich").click()
                expect(page.locator("#rich-editor")).to_be_visible()
                previous=page.locator("#manuscript").input_value()
                page.locator("#rich-editor .rich-line").first.evaluate("""el=>{
                    const r=document.createRange();r.setStart(el.firstChild,0);r.setEnd(el.firstChild,7);
                    const s=getSelection();s.removeAllRanges();s.addRange(r);
                }""")
                page.get_by_role("button",name="Bold",exact=True).click()
                assert page.locator("#manuscript").input_value()==previous
                page.locator("#save-now").click()
                expect(page.locator("#save-status")).to_contain_text("Saved")
                with app.state.store.connect() as db:
                    row=db.execute("SELECT marks FROM projects ORDER BY updated DESC LIMIT 1").fetchone()
                    assert '"bold": true' in row["marks"],row["marks"]
                # Actual rich-mode typing and paragraph creation preserve the source.
                page.locator("#rich-editor").press("Control+End")
                page.keyboard.insert_text("RICHEND")
                assert page.locator("#manuscript").input_value()==previous+"RICHEND"
                page.keyboard.press("Enter")
                page.keyboard.insert_text("Second line")
                assert page.locator("#manuscript").input_value()==previous+"RICHEND\nSecond line"
                previous=page.locator("#manuscript").input_value()
                # Grammar suggestions are individually unchecked by default.
                page.locator("#mode-full").click()
                page.locator("#manuscript").fill(previous+"\nThe the story has a apple.\n")
                page.locator("#proofread-open").click()
                expect(page.locator("#bulk-operation")).to_have_value("grammar")
                expect(page.locator(".suggestion-row")).to_have_count(2)
                expect(page.locator("#dialogue-apply")).to_be_disabled()
                page.locator(".suggestion-row input").first.check()
                page.locator("#dialogue-apply").click()
                assert "The story has a apple." in page.locator("#manuscript").input_value()
                page.locator("#mode-pages").click()
                expect(page.locator("#page-editor")).to_be_enabled()
                page.locator("#page-refresh").click()
                expect(page.locator("#page-editor")).to_be_enabled()
                original_text=page.locator("#manuscript").input_value()
                if os.environ.get("PBR_SCREENSHOT_DIR"):
                    page.screenshot(path=str(Path(os.environ["PBR_SCREENSHOT_DIR"])/"pbr-pages.png"))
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
                page.locator("#header_text").fill("The Library")
                page.locator("#footer_text").fill("Test Author")
                page.locator("#inside").fill("1.10")
                page.locator("#outside").fill("0.65")
                page.locator("#apply-format").click()
                expect(page.locator("#pdf-preview")).to_be_visible(timeout=30000)
                page.locator('[data-view="reader"]').click()
                expect(page.locator("#reader-pages img").first).to_be_visible(timeout=30000)
                expect(page.locator("#reader-mode")).to_have_value("facing")
                expect(page.locator(".reader-blank")).to_have_count(1)
                page.locator("#reader-next").click()
                expect(page.locator("#reader-pages img")).to_have_count(2)
                page.locator("#reader-mode").select_option("single")
                expect(page.locator("#reader-pages img")).to_have_count(1)
                expect(page.locator("#speech-voice option")).to_have_count(1)
                page.locator("#speech-test").click()
                expect(page.locator("#speech-status")).to_contain_text("Reading complete")
                if os.environ.get("PBR_SCREENSHOT_DIR"):
                    page.screenshot(path=str(Path(os.environ["PBR_SCREENSHOT_DIR"])/"pbr-reader.png"))
                page.locator('[data-view="export"]').click()
                with page.expect_download() as dl:
                    page.locator("#download-docx").click()
                assert dl.value.suggested_filename.endswith(".docx")
                page.locator('[data-view="dialogue"]').click()
                page.locator("#bulk-operation").select_option("dialogue")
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
                print("Browser workflow passed: login, working pages, chapter navigation, rich text, individual grammar and bulk approvals, PDF facing pages, simulated speech, Word download, revisions, Norbert and mobile width.")
        finally:
            server.should_exit=True
            thread.join(timeout=5)
if __name__=="__main__":main()
