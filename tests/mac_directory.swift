// Run with swiftc ios/MacDirectory.swift tests/mac_directory.swift -o /tmp/duo-directory-test
import Foundation

@main
struct DirectoryTests {
    static func main() throws {
        let suite = "mac-directory-tests-" + UUID().uuidString
        let defaults = UserDefaults(suiteName: suite)!
        defer { defaults.removePersistentDomain(forName: suite) }
        let a = MacEndpoint(host: "work.demo.ts.net", name: "工作 Mac")
        let b = MacEndpoint(host: "home.demo.ts.net", name: "家里的 Mac")
        let other = MacEndpoint(host: "other.foreign.ts.net", name: "Other")
        let seeds = try JSONEncoder().encode([a, b, a, other]).base64EncodedString()
        func reopen() -> MacDirectory { MacDirectory(defaults: defaults, home: a.host, seeds: seeds) }

        var directory = reopen()
        precondition(directory.all == [a, b] && directory.last == nil)
        precondition(MacEndpoint.parse(" HTTPS://home.demo.ts.net:47631/\n", name: b.name, network: directory.network) == b)
        for link in ["http://home.demo.ts.net:47631/", "https://home.demo.ts.net", "https://home.demo.ts.net:47631/q",
                     "https://x@home.demo.ts.net:47631/", "https://home.demo.ts.net:47631/?id=x", "https://other.foreign.ts.net:47631/",
                     "https://home.demo.ts.net:47631/#", "https://home.demo.ts.net.evil:47631/", "https://%68ome.demo.ts.net:47631/",
                     "https://home.demo.ts.net:47631/../", "https://home.demo.ts.net:9444", "https://-home.demo.ts.net:47631"] {
            precondition(MacEndpoint.parse(link, network: directory.network) == nil)
        }

        directory.connected(b, name: b.name)
        directory = reopen()
        precondition(directory.last == b && directory.others == [a])
        let c = MacEndpoint.parse("https://extra.demo.ts.net:47631", network: directory.network)!
        directory.add(c)
        // Saving an offline Mac, a failed attempt, and a foreign origin can't replace the last successful connection.
        directory.connected(other, name: "wrong")
        directory = reopen()
        precondition(directory.last == b && directory.others == [a, c])
        directory.connected(a, name: a.name)
        precondition(reopen().last == a)
        directory.forget(a)
        precondition(reopen().all == [b,c] && reopen().last == nil)
        directory.add(a)
        directory.connected(a, name: a.name)
        precondition(reopen().last == a)
        let resigned = MacDirectory(defaults: defaults, home: "", seeds: "")
        precondition(resigned.last == a && resigned.others == [b,c])
        let switched = MacDirectory(defaults: defaults, home: other.host, seeds: "")
        precondition(switched.last == nil && switched.all.map(\.host) == [other.host])
        print("Mac selection, offline launch, remembered host, validation, removal and re-signing passed")
    }
}
