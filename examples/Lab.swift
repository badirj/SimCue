import SwiftUI

@main struct Lab: App {
    @AppStorage("completed") var completed = false
    let prefs = UserDefaults.standard
    var body: some Scene {
        WindowGroup {
            let premium = prefs.bool(forKey: "SimCuePremium")
            let days = prefs.integer(forKey: "SimCueStreak")
            let offline = prefs.string(forKey: "SimCueNetwork") == "offline"
            let tr = Locale.preferredLanguages.first?.hasPrefix("tr") == true
            ZStack {
                Color(red: 0.05, green: 0.08, blue: 0.11).ignoresSafeArea()
                VStack(alignment: .leading, spacing: 20) {
                    Label("CUE LAB", systemImage: "square.stack.3d.up.fill")
                        .font(.headline).tracking(2).foregroundStyle(.mint)
                    Spacer()
                    Image(systemName: offline ? "wifi.slash" : premium ? "crown.fill" : days > 0 ? "flame.fill" : "hand.wave.fill")
                        .font(.system(size: 66)).foregroundStyle(.mint)
                    Text(offline ? (tr ? "Bağlantı yok" : "Offline") :
                         premium ? "Premium" :
                         days > 0 ? (tr ? "\(days) gün" : "\(days) day streak") :
                         completed ? (tr ? "Ana ekran" : "Home") : (tr ? "Hoş geldin" : "Welcome"))
                        .font(.system(size: 44, weight: .bold, design: .rounded))
                    Text(Locale.preferredLanguages.first ?? "").foregroundStyle(.secondary)
                    Spacer()
                    if !completed && !premium && days == 0 && !offline {
                        Button { completed = true } label: {
                            Text(tr ? "Başla" : "Get started").frame(maxWidth: .infinity).padding(10)
                        }.buttonStyle(.borderedProminent).tint(.mint).foregroundStyle(.black)
                    }
                }.padding(30)
            }.preferredColorScheme(.dark)
        }
    }
}
