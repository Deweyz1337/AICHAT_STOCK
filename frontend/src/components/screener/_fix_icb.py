import re

filepath = r"C:\Users\phant\PycharmProjects\TRADINGWEB\frontend\src\components\screener\ICBFilterDropdown.tsx"

with open(filepath, 'r', encoding='utf-8') as f:
    content = f.read()

# 1. Add triggerRef and panelPosition state after isLoading
old1 = "    const [isLoading, setIsLoading] = useState(false);\n    const dropdownRef = useRef<HTMLDivElement>(null);\n    const language = useLanguageStore(state => state.language);"

new1 = "    const [isLoading, setIsLoading] = useState(false);\n    const [panelPosition, setPanelPosition] = useState<{ top: number; left: number } | null>(null);\n    const dropdownRef = useRef<HTMLDivElement>(null);\n    const triggerRef = useRef<HTMLDivElement>(null);\n    const language = useLanguageStore(state => state.language);"

if old1 in content:
    content = content.replace(old1, new1)
    print("Step 1: OK - added triggerRef + panelPosition state")
else:
    print("Step 1: SKIP - pattern not found")

# 2. Add ref to trigger div and compute position on open
old2 = """            <div
                onClick={() => {
                    const newOpen = !isOpen;
                    setIsOpen(newOpen);
                    onOpenChange?.(newOpen);
                }}"""

new2 = """            <div
                ref={triggerRef}
                onClick={() => {
                    const newOpen = !isOpen;
                    if (newOpen && triggerRef.current) {
                        const rect = triggerRef.current.getBoundingClientRect();
                        setPanelPosition({ top: rect.bottom + 4, left: rect.left });
                    }
                    setIsOpen(newOpen);
                    onOpenChange?.(newOpen);
                }}"""

if old2 in content:
    content = content.replace(old2, new2)
    print("Step 2: OK - added triggerRef and position calc")
else:
    print("Step 2: SKIP - pattern not found")

# 3. Add inline style to panel div
old3 = '''<div className={panelClassName || "absolute top-full left-0 mt-2 bg-popover border border-border rounded-lg shadow-xl z-50 min-w-[200px]"}>'''

new3 = '''<div className={panelClassName || "absolute top-full left-0 mt-2 bg-popover border border-border rounded-lg shadow-xl z-50 min-w-[200px]"} style={panelClassName?.includes("fixed") && panelPosition ? { top: panelPosition.top, left: panelPosition.left } : undefined}>'''

if old3 in content:
    content = content.replace(old3, new3)
    print("Step 3: OK - added inline style for fixed positioning")
else:
    print("Step 3: SKIP - pattern not found")

with open(filepath, 'w', encoding='utf-8') as f:
    f.write(content)

print("All done!")
