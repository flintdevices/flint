// Scan for nearby Bluetooth devices
var devices = btScan();
print("Found " + devices.length + " BT devices:");
for (var i = 0; i < devices.length; i++) {
    var d = devices[i];
    print("  " + d.name + "  " + d.addr + "  " + d.rssi + "dBm");
}
