// Renders each page of a PDF to slide-NN.png and contact sheets sheet-N.png (12 numbered slides each).
// usage: swift pdf2png.swift file.pdf outDir  (macOS; used by render_original.py)
import PDFKit
import AppKit
let a = CommandLine.arguments
guard a.count >= 3, let doc = PDFDocument(url: URL(fileURLWithPath: a[1])) else { print("usage: swift pdf2png.swift file.pdf outDir"); exit(1) }
let out = a[2]
try? FileManager.default.createDirectory(atPath: out, withIntermediateDirectories: true)
func save(_ img: NSImage, _ path: String) {
  let rep = NSBitmapImageRep(data: img.tiffRepresentation!)!
  try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: path))
}
var thumbs: [NSImage] = []
for i in 0..<doc.pageCount {
  let page = doc.page(at: i)!
  let box = page.bounds(for: .mediaBox)
  let w: CGFloat = 1280, h = box.height * 1280 / box.width
  let img = page.thumbnail(of: NSSize(width: w, height: h), for: .mediaBox)
  save(img, String(format: "%@/slide-%02d.png", out, i + 1))
  thumbs.append(img)
}
let cols = 4, per = 12, tw: CGFloat = 400, gap: CGFloat = 8
for s in stride(from: 0, to: thumbs.count, by: per) {
  let chunk = Array(thumbs[s..<min(s + per, thumbs.count)])
  let th = tw * chunk[0].size.height / chunk[0].size.width
  let rows = (chunk.count + cols - 1) / cols
  let size = NSSize(width: CGFloat(cols) * (tw + gap) + gap, height: CGFloat(rows) * (th + gap) + gap)
  let sheet = NSImage(size: size)
  sheet.lockFocus()
  NSColor.gray.setFill(); NSRect(origin: .zero, size: size).fill()
  for (k, img) in chunk.enumerated() {
    let x = gap + CGFloat(k % cols) * (tw + gap), y = size.height - CGFloat(k / cols + 1) * (th + gap)
    img.draw(in: NSRect(x: x, y: y, width: tw, height: th))
    let label = NSAttributedString(string: " \(s + k + 1) ", attributes: [.font: NSFont.boldSystemFont(ofSize: 22), .backgroundColor: NSColor.yellow, .foregroundColor: NSColor.black])
    label.draw(at: NSPoint(x: x + 4, y: y + th - 30))
  }
  sheet.unlockFocus()
  save(sheet, String(format: "%@/sheet-%d.png", out, s / per + 1))
}
print("\(doc.pageCount) slides")
