import re

filepath = r"C:\Users\phant\PycharmProjects\TRADINGWEB\frontend\src\components\screener\ICBFilterDropdown.tsx"

with open(filepath, 'r', encoding='utf-8') as f:
    content = f.read()

# Step 1: Add ReactDOM import after the first import line
old_import = 'import { useState, useEffect, useRef } from "react";'
new_import = 'import { useState, useEffect, useRef } from "react";\nimport ReactDOM from "react-dom";'
content = content.replace(old_import, new_import)

# Step 2: Replace the panel rendering to use createPortal
# Find the panel section and wrap it in a portal
old_panel = '''            {/* Dropdown Panel */}
            {isOpen && (
                <div className={panelClassName || "absolute top-full left-0 mt-2 bg-popover border border-border rounded-lg shadow-xl z-50 min-w-[200px]"} style={panelClassName?.includes("fixed") && panelPosition ? { top: panelPosition.top, left: panelPosition.left } : undefined}>'''

new_panel = '''            {/* Dropdown Panel */}
            {isOpen && panelClassName?.includes("fixed") && panelPosition ? ReactDOM.createPortal(
                <div className={panelClassName} style={{ top: panelPosition.top, left: panelPosition.left }}>'''

content = content.replace(old_panel, new_panel)

# Step 3: Find the closing of the panel div and add portal closing
# The panel ends with the footer section closing div, then </div>, then )}
# We need to find the pattern: closing </div>\n            )}
old_close = '''                    </div>
                </div>
            )}'''

new_close = '''                    </div>
                </div>,
                document.body
            ) : isOpen ? (
                <div className={panelClassName || "absolute top-full left-0 mt-2 bg-popover border border-border rounded-lg shadow-xl z-50 min-w-[200px]"}>'''

# This approach is fragile. Let me do a different strategy.
# Instead, let's just find the exact panel block and replace it entirely.

# Revert step 2 and 3, use a different approach
content_original = content  # save

with open(filepath, 'r', encoding='utf-8') as f:
    content = f.read()

# Add ReactDOM import
content = content.replace(
    'import { useState, useEffect, useRef } from "react";',
    'import { useState, useEffect, useRef } from "react";\nimport ReactDOM from "react-dom";'
)

# Find the panel section between line markers
# Strategy: replace the {isOpen && ( ... panel ... )} block
# Let's find it by the unique comment marker

panel_start_marker = '            {/* Dropdown Panel */}\n            {isOpen && (\n                <div className={panelClassName || "absolute top-full left-0 mt-2 bg-popover border border-border rounded-lg shadow-xl z-50 min-w-[200px]"} style={panelClassName?.includes("fixed") && panelPosition ? { top: panelPosition.top, left: panelPosition.left } : undefined}>'

panel_start_replacement = '''            {/* Dropdown Panel - Portal for fixed positioning */}
            {isOpen && (() => {
                const usePortal = panelClassName?.includes("fixed") && panelPosition;
                const panelContent = (
                    <div
                        className={panelClassName || "absolute top-full left-0 mt-2 bg-popover border border-border rounded-lg shadow-xl z-50 min-w-[200px]"}
                        style={usePortal ? { top: panelPosition!.top, left: panelPosition!.left, maxHeight: '70vh', overflowY: 'auto' } : undefined}
                    >'''

# Find the closing of the panel: it ends with </div>\n            )}
# The full panel block ends with:
#                 </div>
#             )}

panel_end_marker = '''                    </div>
                </div>
            )}'''

panel_end_replacement = '''                    </div>
                </div>
                );
                return usePortal ? ReactDOM.createPortal(panelContent, document.body) : panelContent;
            })()}'''

if panel_start_marker in content:
    content = content.replace(panel_start_marker, panel_start_replacement)
    print("Step 1: Panel start replaced OK")
else:
    print("Step 1: FAILED - panel start marker not found")
    # Try to find what's there
    idx = content.find('{/* Dropdown Panel')
    if idx >= 0:
        print(f"  Found dropdown panel comment at position {idx}")
        print(f"  Context: {content[idx:idx+300]}")

if panel_end_marker in content:
    content = content.replace(panel_end_marker, panel_end_replacement, 1)
    print("Step 2: Panel end replaced OK")
else:
    print("Step 2: FAILED - panel end marker not found")

with open(filepath, 'w', encoding='utf-8') as f:
    f.write(content)

print("Done!")
