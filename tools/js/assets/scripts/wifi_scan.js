// Scan for nearby Wi-Fi networks
var nets = wifiScan();
print("Found " + nets.length + " networks:");
for (var i = 0; i < nets.length; i++) {
    var n = nets[i];
    print("  " + n.ssid + "  ch" + n.channel + "  " + n.rssi + "dBm  " + n.security);
}
