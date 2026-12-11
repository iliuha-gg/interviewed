import AppKit
import WebKit

// Запуск с работающим локальным design/preview.py из корня проекта.
@MainActor final class BrowserCheck {
    let window: NSWindow
    let view: WKWebView
    let port: Int
    let output: URL

    init(port: Int, output: URL) {
        self.port = port
        self.output = output
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 390, height: 844),
                          styleMask: [.borderless], backing: .buffered, defer: false)
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        view = WKWebView(frame: window.contentView!.bounds, configuration: config)
        window.contentView = view
    }

    func js(_ expression: String) async throws -> Any? {
        try await view.evaluateJavaScript(expression)
    }

    func waitFor(_ expression: String) async throws {
        for _ in 0..<100 {
            if (try? await js(expression)) as? Bool == true { return }
            try await Task.sleep(for: .milliseconds(50))
        }
        let message = try await js("[location.hash,document.body.innerText.slice(0,200)].join(' ')")
        throw NSError(domain: "BrowserCheck", code: 1, userInfo: [
            NSLocalizedDescriptionKey: "Не выполнена проверка \(expression) · \(message ?? "")"
        ])
    }

    func route(_ path: String, _ condition: String) async throws {
        _ = try await js("location.hash='\(path)'; true")
        try await waitFor("document.querySelector('main').dataset.rendered===location.hash && (" + condition + ")")
    }

    func click(_ selector: String, _ condition: String) async throws {
        _ = try await js("document.querySelector(\"\(selector)\").click();true")
        try await waitFor(condition)
    }

    func shot(_ name: String) async throws {
        _ = try await js("window.scrollTo(0,0)")
        try await Task.sleep(for: .milliseconds(750))
        let image = try await view.takeSnapshot(configuration: nil)
        guard let data = image.tiffRepresentation,
              let png = NSBitmapImageRep(data: data)?.representation(using: .png, properties: [:])
        else { throw NSError(domain: "PNG", code: 2) }
        try png.write(to: output.appendingPathComponent(name + ".png"))
    }

    func checkSize() async throws {
        try await waitFor("document.documentElement.scrollWidth <= innerWidth+1")
        let small = try await js("""
        Array.from(document.querySelectorAll('button,a,input,select,summary')).filter(el=>{
          const r=el.getBoundingClientRect();
          return r.width>0 && r.height>0 && (r.height<43.9 || r.width<43.9) &&
              !el.closest('details:not([open]) > :not(summary)') &&
              !el.classList.contains('skip') && !el.closest('dialog:not([open])');
        }).map(el=>[location.hash,el.tagName,el.id,el.className,el.offsetWidth,el.offsetHeight].join(':')).join('; ')
        """) as? String ?? ""
        if !small.isEmpty { throw NSError(domain: "Размер", code: 4, userInfo: [NSLocalizedDescriptionKey:small]) }

    }

    func run() async throws {
        view.load(URLRequest(url: URL(string: "http://127.0.0.1:\(port)/")!))
        try await waitFor("!!document.querySelector('.cover-action')")
        for theme in ["light", "dark"] {
            try await route("profile", "!!document.querySelector('.profile')")
            try await click("[data-do='theme/\(theme)']", "document.documentElement.dataset.appearance==='\(theme)'")
            try await route("home", "!!document.querySelector('.cover-action')")
            try await shot("home-\(theme)")
            try await route("theory", "!!document.querySelector('#subject-search')")
            try await shot("catalog-\(theme)")
            try await click("a[href='#subject/python']", "document.querySelector('main').innerText.includes('Главы')")
            try await click("a[href='#chapter/chapter-01']", "!!document.querySelector('.row[href*=py-dict]')")
            try await route("lesson/py-dict", "!!document.querySelector('.reader .code')")
            try await shot("reader-\(theme)")
            try await route("stats", "!!document.querySelector('.trend')")
            try await shot("stats-\(theme)")
            try await route("mistakes", "!!document.querySelector('.mistake-summary')")
            try await shot("mistakes-\(theme)")
            try await route("tests", "!!document.querySelector('.testgrid')")
            try await click("a[href='#config/subject']", "!!document.querySelector('#custom-count')")
            try await shot("config-\(theme)")
            _ = try await js("document.querySelector('#custom-count').value='2'; true")
            try await click("[data-do='start']", "!!document.querySelector('.option')")
            try await shot("quiz-\(theme)")
            try await click(".option", "!!document.querySelector('.option.selected')")
            try await click("[data-do='confirm']", "!!document.querySelector('.explanation')")
            try await shot("feedback-\(theme)")
            try await click("[data-do='finish']", "!!document.querySelector('dialog[open]')")
            try await click("[data-do='submit']", "!!document.querySelector('.result')")
            try await shot("result-\(theme)")
        }
        try await route("config/course", "!!document.querySelector('#custom-count')")
        _ = try await js("document.querySelector('#custom-count').value='2'; true")
        try await click("[data-do='start']", "!!document.querySelector('.option')")
        try await click("[data-do='next']", "document.querySelector('.question-step')?.innerText.includes('2 из 2')")
        try await click("[data-do='previous']", "document.querySelector('.question-step')?.innerText.includes('1 из 2')")
        try await click(".option", "!!document.querySelector('.option.selected')")
        try await click("[data-do='confirm']", "!!document.querySelector('.quietnote') && !document.querySelector('.explanation,.option.correct,.option.incorrect')")
        let quizHash = try await js("location.hash") as! String
        let eventsVisible = try await view.callAsyncJavaScript(
            "const s=await (await fetch('/demo/state')).json();return s.attempts.find(a=>a.id===location.hash.split('/')[1]).events.length;",
            arguments: [:], in: nil, contentWorld: .page)
        guard eventsVisible as? Int == 0 else { throw NSError(domain:"Экзамен",code:3) }
        let oldOrigin = try await js("performance.timeOrigin") as! Double
        view.reload()
        try await waitFor("performance.timeOrigin !== \(oldOrigin)")
        try await waitFor("location.hash==='\(quizHash)' && !!document.querySelector('.quietnote')")
        try await click("[data-do='finish']", "!!document.querySelector('dialog[open]')")
        try await click("[data-do='submit']", "!!document.querySelector('.result')")
        try await route("profile", "!!document.querySelector('.profile')")
        try await click("[data-do='theme/light']", "document.documentElement.dataset.appearance==='light'")
        try await route("theory", "!!document.querySelector('#subject-search')")
        _ = try await js("const f=document.querySelector('#subject-search');f.value='абракадабра';f.dispatchEvent(new Event('input',{bubbles:true}));true")
        try await waitFor("document.querySelector('#subjects').innerText.includes('Ничего не найдено')")
        _ = try await js("const f2=document.querySelector('#subject-search');f2.value='';f2.dispatchEvent(new Event('input',{bubbles:true}));true")
        try await route("lesson/py-dict", "!!document.querySelector('.reader')")
        try await click("[data-do='parts']", "!!document.querySelector('dialog[open]')")
        try await click("[data-do='part/1']", "location.hash.includes('concept-') && !document.querySelector('dialog[open]')")
        try await click("[data-do='complete-lesson']", "document.querySelector('[data-do=complete-lesson]').innerText.includes('Снять')")
        try await click("[data-do='complete-lesson']", "!document.querySelector('[data-do=complete-lesson]').innerText.includes('Снять')")
        try await route("stats", "!!document.querySelector('.statsgrid')")
        for days in [7,90,0,30] {
            try await click("[data-do='period/\(days)']", "document.querySelector('.period .on').dataset.do==='period/\(days)'")
        }
        try await route("mistakes", "!!document.querySelector('#mistake-subject')")
        try await click("[data-do='filter/resolved']", "document.querySelector('.segment .on').dataset.do==='filter/resolved'")
        _ = try await js("const s=document.querySelector('#mistake-subject');s.value='sql';s.dispatchEvent(new Event('change',{bubbles:true}));true")
        try await waitFor("!!document.querySelector('main .empty')")
        try await route("profile", "!!document.querySelector('.profile')")
        try await click("[data-do='demo-states']", "!!document.querySelector('dialog[open]')")
        try await click("a[href='#state/offline']", "document.querySelector('main').innerText.includes('Нет подключения')")
        try await click("[data-do='retry']", "!!document.querySelector('.cover')")
        for width in [320,390,430,1080] {
            window.setContentSize(NSSize(width: width, height: width==1080 ? 820 : 844))
            try await waitFor("innerWidth===\(width)")
            for (p,selector) in [("home",".cover"),("theory","#subject-search"),("subject/python","a[href*=chapter]"),("lesson/py-dict",".reader"),("tests",".testgrid"),("config/subject",".settings"),("stats",".statsgrid"),("mistakes","#mistake-subject"),("profile",".profile")] {
                try await route(p, "!!document.querySelector('\(selector)')")
                try await checkSize()
            }
            if width==1080 {
                try await route("home", "!!document.querySelector('.cover')")
                try await shot("desktop-light")
            }
        }
        print("WebKit: маршруты, 320/390/430/1080, практика, экзамен, перезагрузка, снимки — OK")
    }
}

let _ = NSApplication.shared
let directory = URL(fileURLWithPath: CommandLine.arguments.count>2 ? CommandLine.arguments[2] : "design/screenshots")
Task { @MainActor in
    do {
        let suite = BrowserCheck(port: Int(CommandLine.arguments.dropFirst().first ?? "8077") ?? 8077,
                                 output: directory)
        try await suite.run()
        exit(0)
    } catch { print(error.localizedDescription); exit(1) }
}
RunLoop.main.run()
