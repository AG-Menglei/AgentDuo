import SwiftUI
import WebKit

@main
struct AgentDuoPhone: App {
    var body: some Scene {
        WindowGroup { Companion() }
    }
}

private struct Companion: View {
    @State private var error: String?
    @State private var attempt = 0
    @State private var loading = true

    var body: some View {
        ZStack {
            if let error {
                VStack(spacing: 18) {
                    Image(systemName: "desktopcomputer.trianglebadge.exclamationmark")
                        .font(.largeTitle).foregroundStyle(.indigo)
                    Text("无法连接 Mac").font(.title2.bold())
                    Text(error).foregroundStyle(.secondary).multilineTextAlignment(.center)
                    Button("重新连接") {
                        attempt += 1
                        loading = true
                        self.error = nil
                    }.buttonStyle(.borderedProminent).tint(.indigo)
                }.padding(28)
            } else {
                Workspace(error: $error, loading: $loading).id(attempt)
                if loading { ProgressView("正在连接 AgentDuo…") }
            }
        }
    }
}

private struct Workspace: UIViewRepresentable {
    @Binding var error: String?
    @Binding var loading: Bool

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    func makeUIView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        let view = WKWebView(frame: .zero, configuration: config)
        view.navigationDelegate = context.coordinator
        view.allowsBackForwardNavigationGestures = true
        view.scrollView.contentInsetAdjustmentBehavior = .never
        let host = Bundle.main.object(forInfoDictionaryKey: "AgentDuoHost") as? String ?? ""
        guard let url = URL(string: "https://\(host):47631/"), url.host == host, host.hasSuffix(".ts.net") else {
            DispatchQueue.main.async { error = "请用当前 Mac 的 Tailscale 域名重新构建客户端。" }
            return view
        }
        view.load(URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 18))
        return view
    }

    func updateUIView(_ view: WKWebView, context: Context) {}

    final class Coordinator: NSObject, WKNavigationDelegate {
        let workspace: Workspace
        init(_ workspace: Workspace) { self.workspace = workspace }

        func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                     decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            guard let url = action.request.url, let host = url.host, url.user == nil, url.password == nil else {
                decisionHandler(.cancel)
                return
            }
            if url.scheme == "https", host.hasSuffix(".ts.net"), url.port == 47631, url.path == "/" {
                if action.targetFrame == nil {
                    decisionHandler(.cancel)
                    webView.load(action.request)
                } else {
                    decisionHandler(.allow)
                }
                return
            }
            decisionHandler(.cancel)
            if action.navigationType == .linkActivated, ["http", "https"].contains(url.scheme) {
                UIApplication.shared.open(url)
            }
        }

        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            workspace.loading = false
        }

        func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
                     withError error: Error) { failed(error) }

        func webView(_ webView: WKWebView, didFail navigation: WKNavigation!,
                     withError error: Error) { failed(error) }

        private func failed(_ error: Error) {
            guard (error as NSError).code != NSURLErrorCancelled else { return }
            workspace.error = "请检查两端的 Tailscale 连接，确认 Mac 已唤醒，并在 AgentDuo 侧栏开启「连接手机」。\n\n" + error.localizedDescription
        }

        func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
            workspace.error = "页面已停止运行，请重新连接查看任务进度。"
        }
    }
}
