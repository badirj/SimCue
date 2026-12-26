import SwiftUI
import AppKit

struct Config: Decodable {
    struct Scene: Decodable { let title: String? }
    let bundle: String
    let name: String?
    let simulator: String
    let snapshots: [String]
    let scenes: [String: Scene]?
    let locales: [String]?
    let networkHook: Bool?
    let undo: Bool
}

final class Model: ObservableObject {
    @Published var config: Config?
    @Published var expanded = false
    @Published var busy = false
    @Published var status = "Connecting…"
    @Published var failed = false
    @Published var selected = ""
    let cli = Array(CommandLine.arguments.dropFirst())

    func invoke(_ args: [String]) throws -> Data {
        let p = Process(), out = Pipe()
        p.executableURL = URL(fileURLWithPath: cli[0])
        p.arguments = Array(cli.dropFirst()) + args
        p.standardOutput = out
        p.standardError = out
        try p.run()
        let result = out.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit()
        if p.terminationStatus != 0 {
            throw NSError(domain: "SimCue", code: 1, userInfo: [
                NSLocalizedDescriptionKey: String(decoding: result, as: UTF8.self)
            ])
        }
        return result
    }

    func execute(_ args: [String] = [], _ label: String = "Ready") {
        guard !busy else { return }
        busy = true
        failed = false
        status = args.isEmpty ? "Connecting…" : "Applying…"
        DispatchQueue.global().async {
            do {
                if !args.isEmpty { _ = try self.invoke(args) }
                let next = try JSONDecoder().decode(Config.self, from: self.invoke(["list"]))
                DispatchQueue.main.async {
                    self.config = next
                    self.status = label
                    self.selected = args.joined(separator: " ")
                    self.busy = false
                }
            } catch {
                DispatchQueue.main.async {
                    self.status = error.localizedDescription
                    self.failed = true
                    self.busy = false
                }
            }
        }
    }
}

let mint = Color(red: 0.45, green: 0.95, blue: 0.78)
struct Row: View {
    let title: String
    let icon: String
    let active: Bool
    let action: () -> Void
    @State var hover = false
    var body: some View {
        Button(action: action) {
            HStack(spacing: 9) {
                Image(systemName: icon).frame(width: 16).foregroundColor(active ? mint : .secondary)
                Text(title).lineLimit(1)
                Spacer()
                if active { Image(systemName: "checkmark").foregroundColor(mint) }
            }.padding(9).background(active ? mint.opacity(0.13) : Color.white.opacity(hover ? 0.11 : 0.04))
                .cornerRadius(8).contentShape(Rectangle())
        }.buttonStyle(.plain).onHover { hover = $0 }
    }
}

struct Bar: View {
    @ObservedObject var model: Model
    func heading(_ text: String) -> some View {
        Text(text).font(.system(size: 10, weight: .bold)).tracking(1.2).foregroundColor(.secondary).padding(.top, 8)
    }
    func row(_ title: String, _ icon: String, _ args: String...) -> some View {
        Row(title: title, icon: icon, active: model.selected == args.joined(separator: " ")) {
            model.execute(args, title)
        }
    }
    func reset() {
        NSApp.activate(ignoringOtherApps: true)
        let alert = NSAlert()
        alert.messageText = "Reset local data for " + (model.config?.name ?? model.config?.bundle ?? "app") + "?"
        alert.informativeText = "This replaces your undo point. Named snapshots stay available. Keychain and server data stay unchanged."
        alert.addButton(withTitle: "Cancel")
        alert.addButton(withTitle: "Reset data")
        if alert.runModal() == .alertSecondButtonReturn {
            model.execute(["reset", "--yes"], "Local data reset")
        }
    }
    func save() {
        NSApp.activate(ignoringOtherApps: true)
        let alert = NSAlert()
        alert.messageText = "Save app state"
        alert.informativeText = "The app will close and relaunch."
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 240, height: 24))
        field.placeholderString = "onboarding-complete"
        alert.accessoryView = field
        alert.window.initialFirstResponder = field
        alert.addButton(withTitle: "Save")
        alert.addButton(withTitle: "Cancel")
        if alert.runModal() == .alertFirstButtonReturn {
            model.execute(["save", field.stringValue], "Saved " + field.stringValue)
        }
    }
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Image(systemName: "square.stack.3d.up.fill").foregroundColor(mint)
                Text("SimCue").font(.system(size: 16, weight: .bold))
                Spacer()
                Button { model.execute() } label: { Image(systemName: "arrow.clockwise") }.help("Refresh")
                Button { model.expanded = false } label: { Image(systemName: "xmark") }.help("Collapse panel")
            }.buttonStyle(.plain)
            if let c = model.config {
                Text(c.name ?? c.bundle).font(.headline).lineLimit(1).padding(.top, 6)
                Text(c.simulator).foregroundColor(.secondary).font(.caption).lineLimit(1)
                ScrollView {
                    VStack(alignment: .leading, spacing: 5) {
                        if let scenes = c.scenes {
                            heading("SCENES")
                            ForEach(scenes.keys.sorted(by: { ($0 == "onboarding" ? 0 : 1, $0) < ($1 == "onboarding" ? 0 : 1, $1) }), id: \.self) { k in
                                row(scenes[k]?.title ?? k, k == "onboarding" ? "arrow.counterclockwise" : "forward.end.fill", "mock", k)
                            }
                        }
                        heading("SNAPSHOTS")
                        Row(title: "Save current", icon: "plus", active: false, action: save)
                        ForEach(c.snapshots, id: \.self) { k in row(k, "clock.arrow.circlepath", "restore", k) }
                        if c.undo { row("Undo last change", "arrow.uturn.backward", "undo") }
                        Row(title: "Reset local data", icon: "trash", active: false, action: reset)
                        if let locales = c.locales {
                            heading("LANGUAGE")
                            ForEach(locales, id: \.self) { k in row(k, "globe", "locale", k) }
                        }
                        if c.networkHook == true {
                            heading("NETWORK")
                            row("Offline", "wifi.slash", "network", "offline")
                            row("Online", "wifi", "network", "online")
                        }
                    }
                }.disabled(model.busy)
            }
            Spacer(minLength: 0)
            Divider()
            HStack {
                if model.busy { ProgressView().controlSize(.small) }
                else { Circle().fill(model.failed ? Color.orange : mint).frame(width: 6, height: 6) }
                Text(model.status).font(.caption).lineLimit(3).help(model.status)
            }.padding(.top, 4)
        }.padding(14).frame(width: 214, height: 552)
            .background(Color(red: 0.085, green: 0.095, blue: 0.115))
            .overlay(RoundedRectangle(cornerRadius: 16).stroke(Color.white.opacity(0.15)))
            .clipShape(RoundedRectangle(cornerRadius: 16)).preferredColorScheme(.dark)
    }
}

struct Launcher: View {
    @ObservedObject var model: Model
    @State var hover = false
    var body: some View {
        Button {
            model.expanded.toggle()
            if model.expanded && !model.busy { model.execute() }
        } label: {
            HStack(spacing: 7) {
                Image(systemName: "square.stack.3d.up.fill").foregroundColor(mint)
                Text("SimCue").font(.system(size: 13, weight: .semibold))
                Image(systemName: model.expanded ? "chevron.up" : "chevron.down")
                    .font(.system(size: 10, weight: .bold)).foregroundColor(.secondary)
            }
            .frame(width: 112, height: 36)
            .background(Color(red: 0.085, green: 0.095, blue: 0.115))
            .overlay(RoundedRectangle(cornerRadius: 11).stroke(hover || model.expanded ? mint : Color.white.opacity(0.2)))
            .clipShape(RoundedRectangle(cornerRadius: 11))
        }.buttonStyle(.plain).preferredColorScheme(.dark)
            .onHover { hover = $0 }
            .help("Toggle SimCue • Right-click to quit")
            .contextMenu {
                Button("Quit SimCue") { NSApp.terminate(nil) }.disabled(model.busy)
            }
    }
}

final class Panel: NSPanel {
    override var canBecomeKey: Bool { true }

    init<Content: View>(_ view: Content, width: CGFloat, height: CGFloat) {
        super.init(contentRect: NSRect(x: 0, y: 0, width: width, height: height),
                   styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        level = .floating
        hidesOnDeactivate = false
        backgroundColor = .clear
        isOpaque = false
        hasShadow = true
        collectionBehavior = [.fullScreenAuxiliary, .moveToActiveSpace]
        contentView = NSHostingView(rootView: view)
    }

    func place(x: CGFloat, top: CGFloat, in area: CGRect) {
        let point = NSPoint(x: max(area.minX, min(x, area.maxX-frame.width)),
                            y: max(area.minY, min(top-frame.height, area.maxY-frame.height)))
        if frame.origin != point { setFrameOrigin(point) }
        if !isVisible { orderFrontRegardless() }
    }
}

func follow() {
    guard let screen = NSScreen.screens.first else { return }
    let windows = CGWindowListCopyWindowInfo([.optionOnScreenOnly], 0) as? [[String: Any]] ?? []
    for w in windows where w["kCGWindowOwnerName"] as? String == "Simulator" {
        guard let b = w["kCGWindowBounds"] as? [String: CGFloat],
              let x = b["X"], let y = b["Y"], let width = b["Width"], let height = b["Height"],
              width > 180, height > 260, w["kCGWindowLayer"] as? Int == 0 else { continue }
        let phone = CGRect(x: x, y: screen.frame.height-y-height, width: width, height: height)
        let area = (NSScreen.screens.first { $0.frame.contains(CGPoint(x: phone.midX, y: phone.midY)) } ?? screen).visibleFrame
        let right = phone.maxX + 8
        let left = phone.minX - 8
        let useRight = right + panel.frame.width <= area.maxX || area.maxX-right >= left-area.minX
        launcher.place(x: useRight ? right : left-launcher.frame.width, top: phone.maxY-7, in: area)
        if model.expanded {
            panel.place(x: useRight ? right : left-panel.frame.width, top: phone.maxY-52, in: area)
        } else if panel.isVisible { panel.orderOut(nil) }
        return
    }
    if launcher.isVisible { launcher.orderOut(nil) }
    if panel.isVisible { panel.orderOut(nil) }
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let model = Model()
let launcher = Panel(Launcher(model: model), width: 112, height: 36)
let panel = Panel(Bar(model: model), width: 214, height: 552)
follow()
Timer.scheduledTimer(withTimeInterval: 0.25, repeats: true) { _ in follow() }
app.run()
