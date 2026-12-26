import AppKit

// Run from the project root with swift checks/icon.swift.
let root = URL(fileURLWithPath: "Shiqu/Assets.xcassets")
let image = NSBitmapImageRep(bitmapDataPlanes:nil, pixelsWide:1024, pixelsHigh:1024,
  bitsPerSample:8, samplesPerPixel:3, hasAlpha:false, isPlanar:false,
  colorSpaceName:.deviceRGB, bytesPerRow:0, bitsPerPixel:32)!
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep:image)
let ctx = NSGraphicsContext.current!.cgContext
NSGradient(starting: NSColor(red:1,green:0.72,blue:0.06,alpha:1),
           ending: NSColor(red:1,green:0.93,blue:0.38,alpha:1))!
  .draw(in:CGRect(x:0,y:0,width:1024,height:1024),angle:75)
ctx.translateBy(x:512,y:512)
let ink = NSColor(red:0.095,green:0.09,blue:0.13,alpha:1)
for side in [1.0,-1.0] {
  ctx.saveGState()
  ctx.scaleBy(x:side,y:1)
  ink.setFill()
  ctx.move(to:.init(x:-1,y:-302))
  ctx.addCurve(to:.init(x:330,y:-218),control1:.init(x:138,y:-229),control2:.init(x:200,y:-228))
  ctx.addQuadCurve(to:.init(x:362,y:-180),control:.init(x:362,y:-217))
  ctx.addLine(to:.init(x:362,y:124))
  ctx.addQuadCurve(to:.init(x:321,y:158),control:.init(x:362,y:164))
  ctx.addCurve(to:.init(x:-1,y:5),control1:.init(x:179,y:148),control2:.init(x:87,y:90))
  ctx.fillPath()
  NSColor(red:1,green:0.98,blue:0.89,alpha:1).setFill()
  ctx.move(to:.init(x:22,y:-211))
  ctx.addQuadCurve(to:.init(x:270,y:-143),control:.init(x:132,y:-151))
  ctx.addQuadCurve(to:.init(x:293,y:-116),control:.init(x:293,y:-141))
  ctx.addLine(to:.init(x:293,y:82))
  ctx.addQuadCurve(to:.init(x:22,y:-56),control:.init(x:147,y:66))
  ctx.fillPath()
  ctx.restoreGState()
}
func star(_ x:CGFloat,_ y:CGFloat,_ r:CGFloat) {
  ctx.saveGState()
  ctx.translateBy(x:x,y:y)
  ink.setFill()
  ctx.move(to:.init(x:r,y:0))
  for _ in 0..<4 {
    ctx.addCurve(to:.init(x:0,y:r),control1:.init(x:r*0.30,y:r*0.16),control2:.init(x:r*0.16,y:r*0.30))
    ctx.rotate(by:.pi/2)
  }
  ctx.fillPath()
  ctx.restoreGState()
}
star(-21,200,154)
star(176,307,58)
for (folder,name) in [("AppIcon.appiconset","AppIcon"),("Mark.imageset","Mark")] {
  let dir = root.appendingPathComponent(folder)
  try FileManager.default.createDirectory(at:dir,withIntermediateDirectories:true)
  try image.representation(using:.png,properties:[:])!.write(to:dir.appendingPathComponent("\(name).png"))
}
