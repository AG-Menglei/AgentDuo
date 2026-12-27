import AppKit
import CoreImage
import UniformTypeIdentifiers
import WebKit

final class DuoApp: NSObject, NSApplicationDelegate, WKScriptMessageHandler, WKNavigationDelegate, NSWindowDelegate, NSMenuItemValidation {
    var window: NSWindow!
    var web: WKWebView!
    let bridge = Process()
    let input = Pipe()
    let output = Pipe()
    let sender = DispatchQueue(label:"duo.requests")
    var working = false
    var quitting = false
    var closingBridge = false
    var hasConversation = false
    var sidebarVisible = true
    var logLocation = "系统控制台"
    #if PACKAGED
    let root = Bundle.main.resourceURL!
    #else
    let root = Bundle.main.bundleURL.deletingLastPathComponent()
    #endif
    var testMode: Bool { CommandLine.arguments.contains("--verify-ui") }

    @objc func runCommand(_ item:NSMenuItem) {
        guard let command = item.representedObject as? String else { return }
        web.callAsyncJavaScript("window.performCommand(command)", arguments:["command":command], in:nil, in:.page) { _ in }
    }

    func validateMenuItem(_ item:NSMenuItem) -> Bool {
        switch item.representedObject as? String {
        case "sidebar": item.title = sidebarVisible ? "隐藏侧栏" : "显示侧栏"
        case "logs", "exportMD": return hasConversation
        default: break
        }
        return true
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        let bar = NSMenu()
        NSApp.mainMenu = bar
        let app = NSMenu()
        bar.addItem(withTitle:"AgentDuo", action:nil, keyEquivalent:"").submenu = app
        app.addItem(withTitle:"关于 AgentDuo", action:#selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent:"")
        app.addItem(.separator())
        app.addItem(withTitle:"隐藏 AgentDuo", action:#selector(NSApplication.hide(_:)), keyEquivalent:"h")
        app.addItem(withTitle:"退出 AgentDuo", action:#selector(NSApplication.terminate(_:)), keyEquivalent:"q")
        func command(_ menu:NSMenu, _ title:String, _ name:String, _ key:String = "",
                     _ modifiers:NSEvent.ModifierFlags = .command) {
            let item = menu.addItem(withTitle:title,action:#selector(runCommand(_:)),keyEquivalent:key)
            item.target = self
            item.representedObject = name
            item.keyEquivalentModifierMask = modifiers
        }
        let file = NSMenu(title:"文件")
        bar.addItem(withTitle:"文件",action:nil,keyEquivalent:"").submenu = file
        command(file,"新建任务","new","n")
        command(file,"导出 Markdown…","exportMD","e",[.command,.shift])
        command(file,"会话记录","logs")
        let edit = NSMenu(title:"编辑")
        bar.addItem(withTitle:"编辑",action:nil,keyEquivalent:"").submenu = edit
        for (name,action,key) in [("撤销","undo:","z"),("剪切","cut:","x"),("复制","copy:","c"),("粘贴","paste:","v"),("全选","selectAll:","a")] {
            edit.addItem(withTitle:name, action:Selector(action), keyEquivalent:key)
        }
        edit.addItem(.separator())
        command(edit,"搜索项目或任务","search","f")
        let view = NSMenu(title:"显示")
        bar.addItem(withTitle:"显示",action:nil,keyEquivalent:"").submenu = view
        command(view,"隐藏侧栏","sidebar","s",[.control,.command])
        view.addItem(.separator())
        command(view,"放大对话文字","larger","+")
        command(view,"缩小对话文字","smaller","-")
        command(view,"还原对话文字大小","actual","0")
        let menu = NSMenu(title:"窗口")
        bar.addItem(withTitle:"窗口",action:nil,keyEquivalent:"").submenu = menu
        menu.addItem(withTitle:"最小化",action:#selector(NSWindow.performMiniaturize(_:)), keyEquivalent:"m")
        menu.addItem(withTitle:"关闭",action:#selector(NSWindow.performClose(_:)), keyEquivalent:"w")
        let help = NSMenu(title:"帮助")
        bar.addItem(withTitle:"帮助",action:nil,keyEquivalent:"").submenu = help
        command(help,"AgentDuo 使用说明","help","?")
        let conf = WKWebViewConfiguration()
        conf.websiteDataStore = .nonPersistent()
        conf.userContentController.add(self, name:"duo")
        web = WKWebView(frame:.zero, configuration:conf)
        web.navigationDelegate = self
        window = NSWindow(contentRect:NSRect(x:0,y:0,width:1160,height:780),
                          styleMask:[.titled,.closable,.miniaturizable,.resizable,.fullSizeContentView],
                          backing:.buffered, defer:false)
        window.minSize = NSSize(width:890,height:620)
        window.titleVisibility = .hidden
        window.titlebarAppearsTransparent = true
        window.title = "AgentDuo"
        window.delegate = self
        window.contentView = web
        window.center()
        if !testMode { window.setFrameAutosaveName("AgentDuo") }
        let ui = root.appendingPathComponent("ui")
        guard FileManager.default.fileExists(atPath:root.appendingPathComponent("src/duo.py").path),
              FileManager.default.fileExists(atPath:ui.appendingPathComponent("index.html").path) else {
            #if PACKAGED
            fail("应用资源不完整，请从 DMG 重新安装 AgentDuo。")
            #else
            fail("请将 AgentDuo.app 放在包含 src、bin 和 ui 的 AgentDuo 项目文件夹内。")
            #endif
            return
        }
        do {
            #if PACKAGED
            let python = ["/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"]
                .first { FileManager.default.isExecutableFile(atPath:$0) } ?? "/usr/bin/python3"
            #else
            let python = "/usr/bin/python3"
            #endif
            bridge.executableURL = URL(fileURLWithPath:python)
            bridge.arguments = ["-E","-s","-B","-u",root.appendingPathComponent("src/duo.py").path,"bridge"]
            bridge.currentDirectoryURL = root
            bridge.standardInput = input
            bridge.standardOutput = output
            bridge.standardError = diagnosticLog()
            try bridge.run()
        } catch { fail(error.localizedDescription); return }
        DispatchQueue.global().async { [self] in
            var buffer = Data()
            while true {
                let bytes = output.fileHandleForReading.availableData
                if bytes.isEmpty { break }
                buffer.append(bytes)
                while let pos = buffer.firstIndex(of:10) {
                    let record = Data(buffer[..<pos])
                    buffer.removeSubrange(...pos)
                    DispatchQueue.main.async {
                        if let obj = try? JSONSerialization.jsonObject(with:record) as? [String:Any] {
                            if let kind = obj["type"] as? String, ["state", "mobileActivity"].contains(kind) {
                                self.working = obj["active"] is String
                            }
                            if obj["type"] as? String == "markdownExport",
                               let filename = obj["filename"] as? String, let text = obj["text"] as? String {
                                self.saveMarkdown(filename, text)
                                return
                            }
                            self.deliver(obj)
                        }
                    }
                }
            }
            DispatchQueue.main.async {
                if !self.quitting {
                    self.working = false
                    self.fail("本地服务意外退出。请确认已安装 Python 3.9 或更新版本，或在终端运行 xcode-select --install 安装命令行工具。\n\n诊断日志位于\n" + self.logLocation)
                }
            }
        }
        web.loadFileURL(ui.appendingPathComponent("index.html"), allowingReadAccessTo:ui)
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps:true)
    }

    func diagnosticLog() -> FileHandle {
        let folder = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/AgentDuo")
        let path = folder.appendingPathComponent("bridge.log").path
        do {
            try FileManager.default.createDirectory(at:folder, withIntermediateDirectories:true,
                                                    attributes:[.posixPermissions:0o700])
            let fd = Darwin.open(path, O_WRONLY | O_CREAT | O_APPEND | O_NOFOLLOW | O_CLOEXEC, 0o600)
            guard fd >= 0 else { return .standardError }
            let handle = FileHandle(fileDescriptor:fd, closeOnDealloc:true)
            if try handle.seekToEnd() >= 1_048_576 { try handle.truncate(atOffset:0) }
            try handle.write(contentsOf:Data("\n[\(Date())] AgentDuo bridge\n".utf8))
            logLocation = path
            return handle
        } catch {
            return .standardError
        }
    }

    func fail(_ text: String) {
        let alert = NSAlert()
        alert.messageText = "AgentDuo 无法运行"
        alert.informativeText = text
        alert.runModal()
        NSApp.terminate(nil)
    }

    func deliver(_ obj: [String:Any]) {
        var data = obj
        // The QR contains only the address. Access is tied to the device selected on this Mac.
        if obj["type"] as? String == "mobile", let address = obj["url"] as? String,
           let filter = CIFilter(name:"CIQRCodeGenerator", parameters:["inputMessage":Data(address.utf8)]),
           let image = filter.outputImage?.transformed(by:CGAffineTransform(scaleX:6, y:6)),
           let bitmap = CIContext().createCGImage(image, from:image.extent),
           let png = NSBitmapImageRep(cgImage:bitmap).representation(using:.png, properties:[:]) {
            data["qr"] = "data:image/png;base64," + png.base64EncodedString()
        }
        web.callAsyncJavaScript("window.receive(data)", arguments:["data":data], in:nil, in:.page) { _ in }
    }

    func saveMarkdown(_ filename: String, _ text: String) {
        let panel = NSSavePanel()
        panel.title = "导出 Markdown"
        panel.prompt = "导出"
        panel.message = "导出全部已保存的对话，包含单聊和文本附件。分享前请检查内容。"
        panel.canCreateDirectories = true
        panel.isExtensionHidden = false
        panel.allowedContentTypes = [UTType(filenameExtension:"md") ?? .plainText]
        panel.nameFieldStringValue = filename
        panel.beginSheetModal(for:window) { result in
            guard result == .OK, let url = panel.url else {
                self.deliver(["type":"exportResult"])
                return
            }
            DispatchQueue.global(qos:.userInitiated).async {
                do {
                    try text.write(to:url, atomically:true, encoding:.utf8)
                    DispatchQueue.main.async {
                        self.deliver(["type":"exportResult", "filename":url.lastPathComponent])
                    }
                } catch {
                    DispatchQueue.main.async {
                        self.deliver(["type":"exportResult", "error":"导出失败，请检查保存位置。" + error.localizedDescription])
                    }
                }
            }
        }
    }

    func webView(_ webView:WKWebView, decidePolicyFor action:WKNavigationAction,
                 decisionHandler:@escaping (WKNavigationActionPolicy)->Void) {
        if action.navigationType == .linkActivated, action.sourceFrame.isMainFrame,
           let url = action.request.url, let scheme = url.scheme?.lowercased(),
           ["https", "http"].contains(scheme), url.host != nil, url.user == nil, url.password == nil {
            decisionHandler(.cancel)
            NSWorkspace.shared.open(url)
            return
        }
        decisionHandler(action.request.url?.standardizedFileURL == root.appendingPathComponent("ui/index.html").standardizedFileURL ? .allow : .cancel)
    }

    func userContentController(_ userContentController:WKUserContentController, didReceive msg:WKScriptMessage) {
        guard msg.frameInfo.isMainFrame, let data = msg.body as? [String:Any], let op = data["op"] as? String else { return }
        switch op {
        case "viewState":
            hasConversation = data["conversation"] as? Bool ?? false
            sidebarVisible = data["sidebar"] as? Bool ?? true
            window.title = data["title"] as? String ?? "AgentDuo"
        case "pickFolder","pickFiles","pickMobile":
            let picker = NSOpenPanel()
            picker.canChooseDirectories = op != "pickFiles"
            picker.canChooseFiles = !picker.canChooseDirectories
            picker.allowsMultipleSelection = true
            picker.prompt = "选择"
            picker.beginSheetModal(for:window) { result in
                if result == .OK { self.deliver(["type":op,"paths":picker.urls.map { $0.path }]) }
            }
        case "copy":
            guard let text = data["text"] as? String else { return }
            NSPasteboard.general.clearContents()
            NSPasteboard.general.setString(text, forType:.string)
            deliver(["type":"copied"])
        case "drag":
            if let event = NSApp.currentEvent, event.type == .leftMouseDown { window.performDrag(with:event) }
        case "login":
            let file = data["key"] as? String == "agy" ? "Google.command" : "OpenAI.command"
            NSWorkspace.shared.open(root.appendingPathComponent("bin/" + file))
        case "verify":
            if testMode {
                web.evaluateJavaScript("document.getElementById('sample').click()")
                DispatchQueue.main.asyncAfter(deadline:.now()+0.6) {
                    self.web.evaluateJavaScript("""
                        (() => {
                          const sample=document.querySelectorAll('article').length;
                          document.querySelector('[data-tab=result]').click();
                          const verdict=document.getElementById('messages').innerText.includes('PASS');
                          document.getElementById('logs').click();
                          const linked=document.getElementById('info').innerText.includes('在 Codex 打开') &&
                            document.getElementById('info').innerText.includes('复制终端命令');
                          document.getElementById('close').click();
                          document.querySelector('[data-tab=wire]').click();
                          return JSON.stringify({sample,verdict,linked,connected:document.querySelectorAll('.ready').length});
                        })()
                        """) { value, error in print(value ?? error?.localizedDescription ?? "check failed") }
                }
                DispatchQueue.main.asyncAfter(deadline:.now()+1.1) {
                    self.web.evaluateJavaScript("document.querySelectorAll('article details').length") { value, _ in
                        print("wire records",value ?? -1)
                        self.web.evaluateJavaScript("document.querySelector('[data-tab=talk]').click()")
                    }
                }
                DispatchQueue.main.asyncAfter(deadline:.now()+1.6) {
                    #if PACKAGED
                    // Never write a verification screenshot into a signed bundle.
                    NSApp.terminate(nil)
                    #else
                    self.web.takeSnapshot(with:nil) { image, _ in
                        if let d = image?.tiffRepresentation, let png = NSBitmapImageRep(data:d)?.representation(using:.png, properties:[:]) {
                            try? png.write(to:self.root.appendingPathComponent("verification.png"))
                        }
                        NSApp.terminate(nil)
                    }
                    #endif
                }
            }
        default:
            guard let line = try? JSONSerialization.data(withJSONObject:data) else { return }
            sender.async { [self] in
                try? input.fileHandleForWriting.write(contentsOf:line + Data([10]))
            }
        }
    }

    func allowClose() -> Bool {
        if !working || quitting { return true }
        let a = NSAlert()
        a.messageText = "停止当前任务并退出？"
        a.informativeText = "已经收到的对话和文件改动都会保留。"
        a.addButton(withTitle:"继续运行")
        a.addButton(withTitle:"停止并退出")
        return a.runModal() == .alertSecondButtonReturn
    }
    func windowShouldClose(_ sender:NSWindow)->Bool {
        if allowClose() { quitting = true; return true }
        return false
    }
    func applicationShouldTerminate(_ app:NSApplication) -> NSApplication.TerminateReply {
        if closingBridge { return .terminateLater }
        if !allowClose() { return .terminateCancel }
        quitting = true
        guard bridge.isRunning else { return .terminateNow }
        closingBridge = true
        // Do not block AppKit on a full input pipe or on a hung child. Allow
        // Python's eight-second cancellation window before sending SIGTERM.
        sender.async { [self] in try? input.fileHandleForWriting.close() }
        let start = ProcessInfo.processInfo.systemUptime
        var terminated = false
        let timer = Timer(timeInterval:0.1, repeats:true) { [self] timer in
            let elapsed = ProcessInfo.processInfo.systemUptime - start
            if !bridge.isRunning || elapsed >= 11 {
                timer.invalidate()
                if bridge.isRunning { Darwin.kill(bridge.processIdentifier, SIGKILL) }
                app.reply(toApplicationShouldTerminate:true)
            } else if elapsed >= 9 && !terminated {
                terminated = true
                bridge.terminate()
            }
        }
        RunLoop.main.add(timer, forMode:.common)
        RunLoop.main.add(timer, forMode:.modalPanel)
        return .terminateLater
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ app:NSApplication)->Bool { true }
}

let app = NSApplication.shared
let delegate = DuoApp()
app.delegate = delegate
app.run()
