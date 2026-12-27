import AppKit

// swift src/Icon.swift <output.iconset>
// swift src/Icon.swift --ios ios/Assets.xcassets/AppIcon.appiconset
let args = CommandLine.arguments.dropFirst()
let ios = args.first == "--ios"
guard args.count == (ios ? 2 : 1), let directory = args.last else {
    fputs("Usage: swift src/Icon.swift [--ios] <output-directory>\n", stderr)
    exit(1)
}
let target = URL(fileURLWithPath: directory, isDirectory: true)
try FileManager.default.createDirectory(at: target, withIntermediateDirectories: true)

func renderIcon(pixels: Int, forIOS: Bool) -> Data {
    let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: pixels, pixelsHigh: pixels,
        bitsPerSample: 8, samplesPerPixel: forIOS ? 3 : 4, hasAlpha: !forIOS, isPlanar: false,
        colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 32)!
    NSGraphicsContext.saveGraphicsState()
    defer { NSGraphicsContext.restoreGraphicsState() }
    let ctx = NSGraphicsContext(bitmapImageRep: bitmap)!
    NSGraphicsContext.current = ctx
    let r = CGFloat(pixels) / 1024
    ctx.cgContext.scaleBy(x: r, y: r)

    let shape: NSBezierPath
    if forIOS {
        // iOS applies the corner mask and shadow to the full, opaque square.
        shape = NSBezierPath(rect: NSRect(x: 0, y: 0, width: 1024, height: 1024))
    } else {
        shape = NSBezierPath(roundedRect: NSRect(x: 90, y: 90, width: 844, height: 844),
                             xRadius: 193, yRadius: 193)
        NSGraphicsContext.saveGraphicsState()
        let shadow = NSShadow()
        shadow.shadowOffset = NSSize(width: 0, height: -16)
        shadow.shadowColor = NSColor.black.withAlphaComponent(0.3)
        shadow.shadowBlurRadius = 27
        shadow.set()
        NSColor.white.setFill()
        shape.fill()
        NSGraphicsContext.restoreGraphicsState()
    }
    let c1 = NSColor(red: 0.55, green: 0.53, blue: 1, alpha: 1)
    let c2 = NSColor(red: 0.24, green: 0.17, blue: 0.79, alpha: 1)
    NSGradient(starting: c1, ending: c2)!.draw(in: shape, angle: -70)
    NSColor.white.setStroke()
    for i in 0...1 {
        ctx.cgContext.saveGState()
        if i == 1 {
            ctx.cgContext.translateBy(x: 1024, y: 1024)
            ctx.cgContext.rotate(by: .pi)
            NSColor(red: 0.63, green: 0.97, blue: 0.96, alpha: 1).setStroke()
        }
        let line = NSBezierPath()
        line.lineCapStyle = .round
        line.lineJoinStyle = .round
        line.lineWidth = 67
        line.move(to: NSPoint(x: 592, y: 757))
        line.line(to: NSPoint(x: 415, y: 757))
        line.curve(to: NSPoint(x: 246, y: 589), controlPoint1: NSPoint(x: 318, y: 757), controlPoint2: NSPoint(x: 246, y: 689))
        line.line(to: NSPoint(x: 246, y: 327))
        line.line(to: NSPoint(x: 387, y: 467))
        line.line(to: NSPoint(x: 456, y: 467))
        line.curve(to: NSPoint(x: 586, y: 597), controlPoint1: NSPoint(x: 532, y: 467), controlPoint2: NSPoint(x: 586, y: 521))
        line.stroke()
        ctx.cgContext.restoreGState()
    }
    return bitmap.representation(using: .png, properties: [:])!
}

if ios {
    try renderIcon(pixels: 1024, forIOS: true).write(to: target.appendingPathComponent("AgentDuo.png"))
} else {
    for size in [16, 32, 128, 256, 512] {
        for factor in [1, 2] {
            let name = "icon_\(size)x\(size)" + (factor == 2 ? "@2x" : "") + ".png"
            try renderIcon(pixels: size * factor, forIOS: false).write(to: target.appendingPathComponent(name))
        }
    }
}
