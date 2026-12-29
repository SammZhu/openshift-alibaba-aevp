import AppKit
import CoreImage
let seat = CommandLine.arguments[1]
guard ["A","B"].contains(seat) else {exit(1)}
let input = FileHandle.standardInput.readDataToEndOfFile()
guard let seed=String(data:input,encoding:.ascii), seed.count==32, seed.allSatisfy({ "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567".contains($0) }) else {exit(1)}
let uri="otpauth://totp/AEVP-Custody:Holder-\(seat)?secret=\(seed)&issuer=AEVP-Custody&algorithm=SHA1&digits=6&period=30"
let filter=CIFilter(name:"CIQRCodeGenerator")!
filter.setValue(Data(uri.utf8),forKey:"inputMessage")
let ci=filter.outputImage!.transformed(by:CGAffineTransform(scaleX:7,y:7))
let cg=CIContext().createCGImage(ci,from:ci.extent)!
let app=NSApplication.shared
app.setActivationPolicy(.regular)
let alert=NSAlert()
alert.messageText="AEVP-Custody · 保管席 "+seat
alert.informativeText="使用 FreeOTP 扫码并确认已保存 Holder-"+seat+"。请勿截图。3 分钟后自动关闭。"
let size=ci.extent.width+64
let v=NSView(frame:NSRect(x:0,y:0,width:size,height:size))
v.wantsLayer=true
v.layer?.backgroundColor=NSColor.white.cgColor
let iv=NSImageView(frame:v.bounds.insetBy(dx:32,dy:32))
iv.image=NSImage(cgImage:cg,size:ci.extent.size)
v.addSubview(iv)
alert.accessoryView=v
alert.addButton(withTitle:"已扫码保存")
alert.addButton(withTitle:"稍后再试")
alert.window.sharingType = .none
DispatchQueue.main.asyncAfter(deadline:.now()+180){app.abortModal()}
app.activate(ignoringOtherApps:true)
exit(alert.runModal() == .alertFirstButtonReturn ? 0 : 1)
