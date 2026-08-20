import { TerminalHeader } from "./TerminalHeader";
import { StatusBar } from "./StatusBar";
import { MobileBottomTabs } from "./MobileBottomTabs";

interface TerminalLayoutProps {
    children: React.ReactNode;
}

/**
 * App shell uses CSS grid for a stable height budget:
 *   mobile:  header | main | bottom-tabs
 *   desktop: header | main | status-bar
 *
 * Exactly 3 grid children (header / main / footer). Footer renders either
 * StatusBar (desktop) or MobileBottomTabs (mobile) — never both as siblings —
 * so an extra implicit row cannot open a black dead band under main.
 */
export default function TerminalLayout({ children }: TerminalLayoutProps) {
    return (
        <div
            className="grid h-app-dvh w-full overflow-hidden bg-background"
            style={{ gridTemplateRows: "40px minmax(0, 1fr) auto" }}
        >
            <div className="min-h-0 min-w-0">
                <TerminalHeader />
            </div>

            <main className="app-shell-main relative min-h-0 min-w-0 overflow-x-hidden overflow-y-auto md:overflow-hidden">
                {children}
            </main>

            {/* Single footer row: desktop status OR mobile tabs */}
            <div className="min-h-0 min-w-0">
                <StatusBar className="hidden md:flex" />
                <MobileBottomTabs className="md:hidden" />
            </div>
        </div>
    );
}
