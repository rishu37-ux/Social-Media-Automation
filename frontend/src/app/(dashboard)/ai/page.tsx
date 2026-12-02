"use client";

import { useQuery } from "@tanstack/react-query";
import { AIModelSettings, VisualSettings, VoiceSettings } from "@/components/ai-settings";
import { Icon, type IconName } from "@/components/icons";
import { api } from "@/lib/api";
import { t, useLang } from "@/lib/i18n";
import { useStudioSession } from "@/lib/session";

export default function AIPage() {
  const session = useStudioSession();
  const [lang] = useLang();
  const setup = useQuery({ queryKey: ["setup", session.workspaceId], queryFn: api(session).setup });

  return (
    <main className="page">
      <div>
        <p className="eyebrow">{t(lang, "सेटअप", "Setup")}</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-ink">{t(lang, "AI, आवाज़ और वीडियो", "AI, voice & video")}</h1>
        <p className="mt-1 max-w-2xl text-sm text-neutral-600">
          {t(lang, "कौन सा AI पोस्टें सोचे और लिखे, वीडियो में किसकी आवाज़ हो, और फ़ोटो/वीडियो कहाँ से आएँ। हर चीज़ के मुफ़्त विकल्प हैं।",
            "Choose which AI plans and writes your posts, whose voice speaks in videos, and where photos and clips come from. Every part has a free option.")}
        </p>
      </div>
      {setup.data && !setup.data.is_admin ? (
        <p className="card p-4 text-sm text-neutral-700">
          {t(lang, "ये सेटिंग इस portal का admin (जिसने सबसे पहले login किया) बदलता है।", "These settings are managed by this portal's admin (the first person who signed in).")}
        </p>
      ) : (
        <>
          <Section id="model" icon="cpu" title={t(lang, "1. AI model", "1. AI model")}
            sub={t(lang, "Claude, ChatGPT, Gemini या कोई और। कोई भी model चुनें या उसका नाम खुद लिखें।",
              "Claude, ChatGPT, Gemini or any other. Pick a model from the list or type its name.")}>
            <AIModelSettings />
          </Section>
          <Section id="voice" icon="mic" title={t(lang, "2. आवाज़", "2. Voice")}
            sub={t(lang, "वीडियो में बोलने वाली आवाज़। मुफ़्त आवाज़ें बिना चाबी के चलती हैं।", "The voice that narrates videos. Free voices need no key.")}>
            <VoiceSettings />
          </Section>
          <Section id="visuals" icon="film" title={t(lang, "3. फ़ोटो और वीडियो clips", "3. Photos and video clips")}
            sub={t(lang, "पोस्ट के पीछे लगने वाले मुफ़्त, कानूनी फ़ोटो और clips।", "Free, licensed photos and clips used behind your posts.")}>
            <VisualSettings />
          </Section>
        </>
      )}
    </main>
  );
}

function Section({ id, icon, title, sub, children }: { id: string; icon: IconName; title: string; sub: string; children: React.ReactNode }) {
  return (
    <section id={id} className="scroll-mt-24" aria-labelledby={`h-${id}`}>
      <div className="mb-3 flex items-start gap-3">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-ink text-white"><Icon name={icon} className="h-[18px] w-[18px]" /></span>
        <div>
          <h2 id={`h-${id}`} className="text-lg font-semibold text-ink">{title}</h2>
          <p className="text-sm text-neutral-600">{sub}</p>
        </div>
      </div>
      {children}
    </section>
  );
}
