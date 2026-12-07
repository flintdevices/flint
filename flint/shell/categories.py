"""Category fallback icons using Font Awesome 6 Free Solid codepoints."""

CATEGORY_ICONS: dict[str, str] = {
    "WiFi":      chr(0xF1EB),  # fa-wifi
    "Bluetooth": chr(0xF519),  # fa-tower-broadcast
    "IR":        chr(0xF06E),  # fa-eye (no dedicated IR glyph in FA Free)
    "NFC":       chr(0xF0E8),  # fa-sitemap
    "System":    chr(0xF013),  # fa-gear
    "Network":   chr(0xF6FF),  # fa-network-wired
    "Recon":     chr(0xF002),  # fa-magnifying-glass
    "BLE":       chr(0xF519),  # fa-tower-broadcast
    "RF":        chr(0xF519),  # fa-tower-broadcast
    "Files":     chr(0xF07B),  # fa-folder
    "Utils":     chr(0xF7D9),  # fa-screwdriver-wrench
    "Dummy":          chr(0xF0C3),  # fa-flask
    "JS Interpreter": chr(0xF121),  # fa-code
    "Games":          chr(0xF11B),  # fa-gamepad
    "GPS":            chr(0xF124),  # fa-location-arrow
    "LoRa":           chr(0xF519),  # fa-tower-broadcast
    "Tools":          chr(0xF0AD),  # fa-wrench
    "BadUSB":         chr(0xF11C),  # fa-keyboard
}
