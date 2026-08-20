
import { t, useLanguageStore } from "../lib/store/languageStore";

interface PlaceholderPageProps {
    titleKey: string;
    statusKey: string;
}

export default function PlaceholderPage({ titleKey, statusKey }: PlaceholderPageProps) {
    const language = useLanguageStore(state => state.language);

    return (
        <main className="min-h-screen bg-background text-foreground">

            <section className="mx-auto max-w-7xl px-4 py-6">
                <h1 className="text-xl font-semibold">{t(titleKey, language)}</h1>
                <p className="mt-2 max-w-2xl text-sm text-muted-foreground">
                    {t(statusKey, language)}
                </p>
            </section>
        </main>
    );
}
