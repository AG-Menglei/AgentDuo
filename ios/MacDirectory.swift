import Foundation

struct MacEndpoint: Codable, Identifiable, Hashable {
    let host: String
    let name: String
    var id: String { host }
    var address: URL { URL(string: "https://\(host):47631/")! }
    var network: String { String(host.drop(while: { $0 != "." })) }

    // Accept only an AgentDuo root URL. Never import credentials, arbitrary ports or paths.
    static func parse(_ input: String, name: String = "", network: String? = nil) -> MacEndpoint? {
        let value = input.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        guard value.utf8.count < 275,
              value.range(of: #"\Ahttps://[a-z0-9.-]+\.ts\.net:47631/?\z"#, options: .regularExpression) != nil,
              let host = URLComponents(string: value)?.host, host.utf8.count <= 253 else { return nil }
        let labels = host.split(separator: ".", omittingEmptySubsequences: false)
        guard labels.count == 4, labels.allSatisfy({
            (1...63).contains($0.count) && $0.first != "-" && $0.last != "-"
        }) else { return nil }
        let label = name.trimmingCharacters(in: .whitespacesAndNewlines)
        let mac = MacEndpoint(host: host, name: label.isEmpty ? String(labels[0]) : String(label.prefix(60)))
        guard network == nil || network == mac.network else { return nil }
        return mac
    }
}

struct MacDirectory {
    private struct Stored: Codable {
        var entries: [MacEndpoint] = []
        var last: String?
        var removed: Set<String> = []
        var network: String?
    }
    private let defaults: UserDefaults
    private static let key = "AgentDuo.macDirectory.v1"
    private var stored: Stored

    var network: String? { stored.network }
    var last: MacEndpoint? { stored.entries.first { $0.host == stored.last } }
    var others: [MacEndpoint] { stored.entries.filter { $0.host != stored.last } }
    var all: [MacEndpoint] { stored.entries }

    init(defaults: UserDefaults = .standard,
         home: String = Bundle.main.object(forInfoDictionaryKey: "AgentDuoHost") as? String ?? "",
         seeds: String = Bundle.main.object(forInfoDictionaryKey: "AgentDuoDevices") as? String ?? "") {
        self.defaults = defaults
        let previous = defaults.data(forKey: Self.key).flatMap { try? JSONDecoder().decode(Stored.self, from: $0) }
        let primary = MacEndpoint.parse("https://\(home):47631/")
        var next = previous ?? Stored()
        if let primary, primary.network != next.network { next = Stored(network: primary.network) }
        // A development re-sign may omit build-time device settings. Retain local choices then.
        let saved = next.entries
        next.entries.removeAll()
        let bundled = Data(base64Encoded: seeds).flatMap {
            try? JSONDecoder().decode([MacEndpoint].self, from: $0)
        } ?? []
        let candidates = saved + bundled + (primary.map { [$0] } ?? [])
        for item in candidates {
            guard let mac = MacEndpoint.parse("https://\(item.host):47631/", name: item.name, network: next.network),
                  !next.removed.contains(mac.host), !next.entries.contains(where: { $0.host == mac.host })
            else { continue }
            next.network = mac.network
            next.entries.append(mac)
        }
        stored = next
        save()
    }

    private func save() {
        if let data = try? JSONEncoder().encode(stored) { defaults.set(data, forKey: Self.key) }
    }

    mutating func add(_ mac: MacEndpoint) {
        guard stored.network == nil || mac.network == stored.network else { return }
        stored.network = mac.network
        stored.removed.remove(mac.host)
        if let i = stored.entries.firstIndex(where: { $0.host == mac.host }) {
            stored.entries[i] = mac
        } else {
            stored.entries.append(mac)
        }
        save()
    }

    // A successful TLS request or a tap on a row is not an authenticated workspace.
    mutating func connected(_ mac: MacEndpoint, name: String) {
        guard let verified = MacEndpoint.parse(mac.address.absoluteString, name: name, network: network) else { return }
        stored.last = verified.host
        if !all.contains(where: { $0.host == verified.host }) { add(verified) } else { save() }
    }

    mutating func forget(_ mac: MacEndpoint) {
        stored.entries.removeAll { $0.host == mac.host }
        stored.removed.insert(mac.host)
        if stored.last == mac.host { stored.last = nil }
        save()
    }
}
