// Offline checks for the iPhone icon and the mobile UI with synthetic API replies.
import AppKit
import WebKit

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)
let dark = ProcessInfo.processInfo.environment["DUO_TEST_DARK"] == "1"
app.appearance = NSAppearance(named: dark ? .darkAqua : .aqua)
let root = URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
let ui = root.appendingPathComponent("ui")
let iconURL = root.appendingPathComponent("ios/Assets.xcassets/AppIcon.appiconset/AgentDuo.png")
guard let icon = NSBitmapImageRep(data: try Data(contentsOf: iconURL)),
      icon.pixelsWide == 1024, icon.pixelsHigh == 1024, !icon.hasAlpha else {
    fatalError("The iPhone icon must be a 1024 × 1024 RGB image without alpha")
}
for i in 0..<1024 {
    for (x, y) in [(i, 0), (i, 1023), (0, i), (1023, i)] {
        guard let c = icon.colorAt(x: x, y: y)?.usingColorSpace(.sRGB),
              c.blueComponent > 0.6, c.blueComponent > c.redComponent, c.blueComponent > c.greenComponent else {
            fatalError("The purple gradient must reach the iPhone icon edges")
        }
    }
}

final class PhonePreview: NSObject, WKNavigationDelegate {
    var view: WKWebView!
    var window: NSWindow!
    let mock = #"""
        Object.defineProperty(document, 'hidden', {value:false});
        window.sample = {id:'chat',updated:1,status:'done',chair:'codex',participants:['codex'],
          mode:'full',folders:[],title:'测试项目',detail:'完成',messages:[
          {who:'codex',stage:'直接回答',text:'测试 `foo`\n\n```js\nconst a = 1;\n```\n\n'+'测试滚动位置\n\n'.repeat(50)}]};
        window.fetch = async (path,options)=>{
          if(path!=='/api/state')throw new Error('unexpected operation');
          const {id,version}=JSON.parse(options.body);
          const data={name:'Mac',macs:[{name:'Other Mac',url:'https://other.test.ts.net:47631/',online:true}],
            rows:[],projects:['/proj'],active:null,health:{codex:'ready',agy:'ready'},catalogs:{},defaults:{codex:{},agy:{}}};
          if(id===sample.id&&version!==sample.updated)data.task=JSON.parse(JSON.stringify(sample));
          return {ok:true,status:200,json:async()=>data}
        };
        """#
    let checks = #"""
        const check=(value,label)=>{if(!value)throw Error(label)};
        async function open(id){navigate(id);await poll()}
        await open('chat');
        check(settings.mode==='full','initial settings');
        await open(null);
        check(!drafts.has('chat'),'view-only navigation should not create a draft');
        Object.assign(sample,{updated:2,folders:['/proj'],mode:'discuss'});
        await open('chat');
        check(settings.mode==='discuss'&&settings.folders[0]==='/proj','restore latest desktop state');
        $('input').value='不要丢失';
        settings.schedule='parallel';
        await open(null);await open('chat');
        check($('input').value==='不要丢失'&&settings.schedule==='parallel','preserve edited draft');
        Object.assign(sample,{updated:3,folders:['/proj','/extra'],mode:'full'});
        await poll();
        check($('input').value==='不要丢失'&&settings.folders[1]==='/extra','refresh while open');
        check(settings.mode==='discuss','no automatic elevation for unsent text');
        await open(null);
        Object.assign(sample,{updated:4,folders:['/proj'],mode:'edit'});
        await open('chat');
        check(settings.folders.length===1&&$('input').value==='不要丢失','remove obsolete extra root');
        const stream=$('stream');
        stream.scrollTop=stream.scrollHeight-stream.clientHeight-50;
        const pos=stream.scrollTop;
        await poll();
        check(pos>0&&stream.scrollTop===pos,'unchanged polling should not move the reader');
        for(const rule of ['.markdown p code','.md-code-bar']){
          const bg=getComputedStyle(document.querySelector(rule)).backgroundColor;
          check(bg!=='rgba(0, 0, 0, 0)'&&bg!=='transparent','missing fill '+rule)
        }
        devices();
        const link=getComputedStyle(document.querySelector('a.choice'));
        const current=getComputedStyle(document.querySelector('button.choice'));
        check(link.borderRadius===current.borderRadius&&link.borderRadius!=='0px'&&
          link.fontWeight===current.fontWeight&&link.textDecorationLine==='none','Mac picker links');
        check(document.documentElement.scrollWidth<=innerWidth,'horizontal overflow');
        closeSheet();await open('');
        check(DuoRoles.review(settings)&&settings.mode==='full','new phone review mode');
        check($('options').textContent.includes('Codex 执行')&&$('welcome').textContent.includes('只读'),'visible roles');
        $('input').value='部署到测试环境';controls();$('submit').click();
        check($('sheet').open&&$('sheetContent').textContent.includes('Antigravity 只读'),'only Codex gets full permission');
        closeSheet();showOptions();
        const tap=selector=>$('sheetContent').querySelector(selector).click();
        check($('sheetContent').querySelectorAll('[data-member]').length===2,'icon toggles');
        check(!$('sheetContent').querySelector('option[value="both"],option[value="review"]'),'no role dropdown');
        tap('[data-assign=agy]');
        check(settings.executor==='agy'&&settings.chair==='agy','choose Antigravity executor');
        tap('[data-schedule=parallel]');tap('[data-schedule=review]');
        check(settings.executor==='agy'&&DuoRoles.review(settings),'retain choice');
        check($('sheetContent').scrollWidth<=$('sheetContent').clientWidth+1,'picker fits');
        tap('[data-member=agy]');tap('[data-member=codex]');
        check(settings.participants.join()==='codex'&&!DuoRoles.review(settings),'one participant required');
        tap('[data-member=agy]');check(DuoRoles.review(settings)&&settings.executor==='codex','review restored');
        closeSheet();
        Object.assign(sample,{updated:5,mode:'full',schedule:'review',executor:'codex',participants:['codex','agy'],
          messages:[{who:'user',text:'部署'},{who:'codex',stage:'执行交付',text:'已完成'},{who:'agy',stage:'独立验收',text:'PASS'}]});
        await open('chat');$('result').click();
        check($('messages').textContent.includes('已完成')&&$('messages').textContent.includes('PASS'),'review result');
        return 'mobile draft sync, permissions, scroll and appearance passed';
        """#
    func start() throws {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.userContentController.addUserScript(WKUserScript(source:mock, injectionTime:.atDocumentStart, forMainFrameOnly:true))
        let frame = NSRect(x:0,y:0,width:390,height:844)
        view = WKWebView(frame:frame, configuration:config)
        window = NSWindow(contentRect:frame,styleMask:.borderless,backing:.buffered,defer:false)
        window.contentView = view
        view.navigationDelegate = self
        var html = try String(contentsOf:ui.appendingPathComponent("mobile/index.html"), encoding:.utf8)
        for path in ["mobile.css", "roles.css", "markdown.css", "roles.js", "vendor/markdown-it.min.js", "markdown.js", "mobile.js"] {
            let source = try String(contentsOf:ui.appendingPathComponent(path.hasPrefix("mobile.") ? "mobile/" + path : path),encoding:.utf8)
            if path.hasSuffix(".css") {
                html = html.replacingOccurrences(of:"<link rel=\"stylesheet\" href=\"/\(path)\">",with:"<style>\(source)</style>")
            } else {
                html = html.replacingOccurrences(of:"<script src=\"/\(path)\" defer></script>",with:"")
                html = html.replacingOccurrences(of:"</body>",with:"<script>\(source)</script></body>")
            }
        }
        view.loadHTMLString(html, baseURL:nil)
    }
    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        webView.callAsyncJavaScript(checks, arguments:[:], in:nil, in:.page) { result in
            switch result {
            case .success(let value): print(value ?? "passed");exit(0)
            case .failure(let error): print((error as NSError).userInfo);exit(1)
            }
        }
    }
}
let phone = PhonePreview()
try phone.start()
DispatchQueue.main.asyncAfter(deadline:.now()+20) {print("mobile WebKit test timed out");exit(1)}
app.run()
