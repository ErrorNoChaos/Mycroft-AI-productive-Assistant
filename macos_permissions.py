def request_accessibility_permission():
    try:
        from Quartz import AXIsProcessTrusted, AXIsProcessTrustedWithOptions
        from Quartz import kAXTrustedCheckOptionPrompt

        if AXIsProcessTrusted():
            return True

        AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})
        print(
            "⚠️ Keyboard shortcut needs macOS Accessibility permission. "
            "Allow Terminal, iTerm, or Python in System Settings > Privacy & Security > Accessibility."
        )
        return False
    except Exception as e:
        print(f"⚠️ Could not check Accessibility permission: {e}")
        return False
