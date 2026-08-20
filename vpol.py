from playwright.sync_api import sync_playwright
import json
OUT=[]
with sync_playwright() as pw:
    b=pw.chromium.launch(headless=True)
    p=b.new_page(viewport={"width":1400,"height":1600})
    p.add_init_script("window.localStorage.setItem('language-storage', JSON.stringify({state:{language:'vi'},version:0}));")
    p.goto("http://127.0.0.1:5173/policy", wait_until="networkidle")
    p.wait_for_timeout(1500)
    # count policy entries in timeline
    cnt = p.locator("body").inner_text().count
    # click first policy item in timeline
    try:
        p.get_by_text("Thuế tối thiểu toàn cầu", exact=False).first.click()
        p.wait_for_timeout(1200)
        body=p.locator("body").inner_text()
        OUT.append("opened p1 detail; has '750':"+str('750' in body)+" has '122':"+str('122' in body or 'QDMTT' in body))
        OUT.append("body length:"+str(len(body)))
    except Exception as e:
        OUT.append("click err:"+str(e)[:80])
    p.screenshot(path="pol.png", full_page=True)
    b.close()
open("pol_out.txt","w",encoding="utf-8").write("\n".join(OUT))
print("done")
