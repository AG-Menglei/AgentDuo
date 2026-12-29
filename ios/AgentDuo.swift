import SwiftUI
import WebKit

@main
struct AgentDuoPhone: App {
    var body: some Scene {
        WindowGroup { Companion().tint(.indigo) }
    }
}

private struct Companion: View {
    @State private var directory = MacDirectory()
    @State private var path: [MacEndpoint] = []
    @State private var adding = false
    @State private var removing: MacEndpoint?
    @State private var refresh = UUID()
    @Environment(\.scenePhase) private var scene

    var body: some View {
        NavigationStack(path: $path) {
            List {
                VStack(alignment: .leading, spacing: 10) {
                    HStack(spacing: 10) {
                        Image("PhoneMark").resizable().frame(width: 36, height: 36)
                            .clipShape(RoundedRectangle(cornerRadius: 9, style: .continuous))
                            .accessibilityHidden(true)
                        Text("AgentDuo").font(.headline)
                        Spacer()
                        Button { adding = true } label: {
                            Image(systemName: "plus").font(.title3.weight(.medium))
                                .frame(width: 44, height: 44).background(.background, in: Circle())
                        }
                        .accessibilityLabel("添加 Mac").buttonStyle(.borderless)
                    }
                    Text("选择 Mac").font(.largeTitle.bold()).accessibilityAddTraits(.isHeader)
                        .padding(.top, 18)
                    Text("通过 Tailscale 连接你的电脑。").font(.subheadline).foregroundStyle(.secondary)
                }
                .listRowInsets(EdgeInsets(top: 6, leading: 6, bottom: 10, trailing: 6))
                .listRowBackground(Color.clear)

                if let mac = directory.last {
                    Section("上次连接") { row(mac, recent: true) }
                }
                if !directory.others.isEmpty {
                    Section(directory.last == nil ? "我的设备" : "其他设备") {
                        ForEach(directory.others) { mac in row(mac) }
                    }
                }
                if directory.all.isEmpty {
                    Button { adding = true } label: { Label("添加 Mac", systemImage: "plus.circle") }
                }
                Label("在每台 Mac 的 AgentDuo 中开启「连接手机」，并允许这部 iPhone 连接。", systemImage: "lock.shield")
                    .font(.footnote).foregroundStyle(.secondary)
                    .listRowBackground(Color.clear).listRowSeparator(.hidden)
            }
            .listStyle(.insetGrouped)
            .refreshable { refresh = UUID() }
            .onChange(of: scene) { if $0 == .active { refresh = UUID() } }
            .navigationTitle("选择 Mac")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar(.hidden, for: .navigationBar)
            .navigationDestination(for: MacEndpoint.self) { mac in
                Session(mac: mac, onSwitch: { next in
                    guard path.last == mac else { return }
                    path = [next]
                }, onReady: { name in
                    if path.last == mac { directory.connected(mac, name: name) }
                })
                .id(mac.host)
                .navigationTitle(mac.name)
                .navigationBarTitleDisplayMode(.inline)
                .toolbar(.visible, for: .navigationBar)
            }
            .sheet(isPresented: $adding) {
                AddMac(directory: directory) { directory.add($0) }
            }
            .alert("从列表移除这台 Mac？", isPresented: Binding(
                get: { removing != nil }, set: { if !$0 { removing = nil } }
            ), presenting: removing) { mac in
                Button("移除", role: .destructive) { directory.forget(mac) }
                Button("取消", role: .cancel) {}
            } message: { mac in
                Text("只移除本机保存的「\(mac.name)」，不会撤销授权或停止任务。")
            }
        }
    }

    private func row(_ mac: MacEndpoint, recent: Bool = false) -> some View {
        Button { path = [mac] } label: {
            MacRow(mac: mac, recent: recent, refresh: refresh)
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("mac." + mac.host)
        .swipeActions(allowsFullSwipe: false) {
            Button(role: .destructive) { removing = mac } label: {
                Label("移除", systemImage: "trash")
            }
        }
    }
}

// A manifest probe never fetches conversations and never blocks the device chooser.
private final class NoRedirects: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

private struct MacRow: View {
    let mac: MacEndpoint
    let recent: Bool
    let refresh: UUID
    @State private var reachable: Bool?
    @Environment(\.dynamicTypeSize) private var type

    var body: some View {
        HStack(spacing: 14) {
            if !type.isAccessibilitySize {
                Image(systemName: "laptopcomputer").font(.title2.weight(.medium))
                    .foregroundStyle(recent ? Color.white : Color.indigo)
                    .frame(width: 48, height: 48)
                    .background(recent ? Color.indigo : Color.indigo.opacity(0.11),
                                in: RoundedRectangle(cornerRadius: 14, style: .continuous))
                    .accessibilityHidden(true)
            }
            VStack(alignment: .leading, spacing: 6) {
                Text(mac.name).font(.headline).foregroundStyle(.primary)
                HStack(spacing: 6) {
                    Circle().fill(reachable == true ? Color.green : Color.secondary.opacity(0.55))
                        .frame(width: 8, height: 8)
                    Text(reachable.map { $0 ? "可连接" : "未响应，点按重试" } ?? "正在检查…")
                }.font(.subheadline).foregroundStyle(.secondary)
            }
            Spacer(minLength: 0)
            Image(systemName: "chevron.right").font(.footnote.weight(.semibold))
                .foregroundStyle(.tertiary).accessibilityHidden(true)
        }
        .padding(.vertical, 10).contentShape(Rectangle())
        .accessibilityElement(children: .combine)
        .accessibilityHint("打开这台 Mac 的会话")
        .task(id: refresh) {
            reachable = nil
            let config = URLSessionConfiguration.ephemeral
            config.httpShouldSetCookies = false
            config.timeoutIntervalForResource = 5
            let session = URLSession(configuration: config, delegate: NoRedirects(), delegateQueue: nil)
            defer { session.invalidateAndCancel() }
            struct Manifest: Decodable { let name: String }
            do {
                let (data, response) = try await session.data(from: mac.address.appendingPathComponent("manifest.webmanifest"))
                let valid = (response as? HTTPURLResponse)?.statusCode == 200 &&
                    (try? JSONDecoder().decode(Manifest.self, from: data))?.name == "AgentDuo"
                if !Task.isCancelled { reachable = valid }
            } catch {
                if !Task.isCancelled { reachable = false }
            }
        }
    }
}

private struct AddMac: View {
    let directory: MacDirectory
    let save: (MacEndpoint) -> Void
    @State private var address = ""
    @State private var name = ""
    @Environment(\.dismiss) private var dismiss

    private var mac: MacEndpoint? { MacEndpoint.parse(address, name: name, network: directory.network) }
    private var duplicate: Bool { directory.all.contains { $0.host == mac?.host } }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField("粘贴 Mac 的连接地址", text: $address, axis: .vertical)
                        .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                    TextField("设备名称（选填）", text: $name)
                } footer: {
                    if duplicate {
                        Text("这台 Mac 已在列表中。")
                    } else if !address.isEmpty && mac == nil {
                        Text("请使用同一 Tailscale 网络中 AgentDuo 提供的 HTTPS 地址，端口为 47631。")
                    } else {
                        Text("在 Mac 上打开「连接手机」，点按地址复制。仅添加你信任的 Mac。")
                    }
                }
            }
            .navigationTitle("添加 Mac").navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("取消") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("添加") { if let mac { save(mac); dismiss() } }.disabled(mac == nil || duplicate)
                }
            }
        }
    }
}

private struct Session: View {
    let mac: MacEndpoint
    let onSwitch: (MacEndpoint) -> Void
    let onReady: (String) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var error: String?
    @State private var attempt = UUID()
    @State private var loading = true

    var body: some View {
        ZStack {
            if let error {
                ScrollView {
                    VStack(spacing: 16) {
                        Image(systemName: "laptopcomputer.trianglebadge.exclamationmark")
                            .font(.largeTitle).foregroundStyle(.indigo)
                        Text("无法连接这台 Mac").font(.title2.bold())
                        Text(error).foregroundStyle(.secondary)
                        Button("选择其他 Mac") { dismiss() }.buttonStyle(.borderedProminent)
                        Button("重新连接") {
                            attempt = UUID()
                            loading = true
                            self.error = nil
                        }
                    }.multilineTextAlignment(.center).controlSize(.large).padding(28).padding(.top, 44)
                }
            } else {
                Workspace(mac: mac, error: $error, loading: $loading, onSwitch: onSwitch, onReady: onReady)
                    .id(attempt).ignoresSafeArea(.container, edges: .bottom)
                if loading {
                    VStack(spacing: 18) {
                        ProgressView("正在连接…")
                        Button("选择其他 Mac") { dismiss() }.buttonStyle(.bordered)
                    }
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .background(.background)
                }
            }
        }
    }
}

private struct Workspace: UIViewRepresentable {
    let mac: MacEndpoint
    @Binding var error: String?
    @Binding var loading: Bool
    let onSwitch: (MacEndpoint) -> Void
    let onReady: (String) -> Void

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    func makeUIView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        let scripts = config.userContentController
        scripts.add(context.coordinator, contentWorld: .defaultClient, name: "workspaceReady")
        // The Mac shows its header only after an authorized /api/state reply.
        // Watch only this indicator, including when a phone is approved after loading.
        let ready = """
        (() => {
            const header = document.querySelector('header');
            const label = document.querySelector('#host span');
            if (!header || !label) return;
            const observer = new MutationObserver(check);
            function check() {
                if (header.hidden || !label.textContent.trim()) return;
                observer.disconnect();
                window.webkit.messageHandlers.workspaceReady.postMessage(label.textContent.trim());
            }
            observer.observe(header, { attributes: true, attributeFilter: ['hidden'], childList: true, subtree: true });
            check();
        })();
        """
        scripts.addUserScript(WKUserScript(source: ready, injectionTime: .atDocumentEnd,
                                           forMainFrameOnly: true, in: .defaultClient))
        let view = WKWebView(frame: .zero, configuration: config)
        view.navigationDelegate = context.coordinator
        view.scrollView.contentInsetAdjustmentBehavior = .never
        view.load(URLRequest(url: mac.address, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 18))
        return view
    }

    func updateUIView(_ view: WKWebView, context: Context) {}

    static func dismantleUIView(_ view: WKWebView, coordinator: Coordinator) {
        coordinator.active = false
        view.configuration.userContentController.removeScriptMessageHandler(forName: "workspaceReady",
                                                                            contentWorld: .defaultClient)
        view.navigationDelegate = nil
        view.stopLoading()
    }

    final class Coordinator: NSObject, WKNavigationDelegate, WKScriptMessageHandler {
        let workspace: Workspace
        var active = true
        init(_ workspace: Workspace) { self.workspace = workspace }

        func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
            let origin = message.frameInfo.securityOrigin
            guard active, message.frameInfo.isMainFrame, origin.protocol == "https", origin.port == 47631,
                  origin.host == workspace.mac.host, let name = message.body as? String, !name.isEmpty else { return }
            workspace.onReady(name)
        }

        func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                     decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            guard active, let url = action.request.url, url.user == nil, url.password == nil else {
                decisionHandler(.cancel)
                return
            }
            if url.scheme == "https", url.port == 47631, url.host == workspace.mac.host,
               url.path == "/", action.targetFrame?.isMainFrame == true {
                decisionHandler(.allow)
                return
            }
            decisionHandler(.cancel)
            if action.targetFrame?.isMainFrame == true, action.navigationType != .linkActivated {
                workspace.error = "连接地址已改变。请返回设备列表，核对这台 Mac 的连接地址。"
                return
            }
            guard action.navigationType == .linkActivated else { return }
            if let next = MacEndpoint.parse(url.absoluteString, network: workspace.mac.network) {
                if next.host != workspace.mac.host { workspace.onSwitch(next) }
            } else if ["http", "https"].contains(url.scheme) {
                UIApplication.shared.open(url)
            }
        }

        func webView(_ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
                     decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
            if response.isForMainFrame, let http = response.response as? HTTPURLResponse, http.statusCode != 200 {
                decisionHandler(.cancel)
                if active { workspace.error = "请检查这台 Mac 的手机连接和设备授权（HTTP \(http.statusCode)）。" }
            } else {
                decisionHandler(.allow)
            }
        }

        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            if active { workspace.loading = false }
        }

        func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
                     withError error: Error) { failed(error) }

        func webView(_ webView: WKWebView, didFail navigation: WKNavigation!,
                     withError error: Error) { failed(error) }

        private func failed(_ error: Error) {
            guard active, (error as NSError).code != NSURLErrorCancelled else { return }
            workspace.error = "请检查两端的 Tailscale 连接，确认 Mac 已唤醒并开启「连接手机」。\n\n" + error.localizedDescription
        }

        func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
            if active { workspace.error = "页面已停止运行，请重新连接查看任务进度。" }
        }
    }
}
