# Social Studio: असली इस्तेमाल के लिए setup (कदम-दर-कदम)

यह guide आपको एक server पर Social Studio चालू करने से लेकर पहली पोस्ट तक ले जाती है।
हर जगह जहाँ हो सके, **मुफ़्त / open-source** विकल्प चुना गया है।

---

## कुल खर्च: ₹0 से शुरू

| चीज़ | मुफ़्त विकल्प | Paid विकल्प (ज़रूरी नहीं) |
|---|---|---|
| Server | Oracle Cloud "Always Free" (ARM, 4 CPU, 24 GB RAM; ARM पर अभी test नहीं हुआ) | कोई भी VPS, 2 CPU / 4 GB RAM, लगभग ₹500–1000/महीना |
| Domain + HTTPS | DuckDNS का मुफ़्त subdomain, HTTPS Caddy अपने-आप लेता है | अपना domain, लगभग ₹100–800/साल |
| AI (पोस्ट लिखने वाला) | **Gemini** (Google AI Studio, free tier), **Groq** (free tier), OpenRouter के `:free` models, या **Ollama** (पूरी तरह open-source, आपके server पर) | Claude, ChatGPT |
| आवाज़ (voiceover) | **Edge** आवाज़ें (बिना key, हिंदी में), **Piper** (open-source, offline) | ElevenLabs |
| फ़ोटो/वीडियो clips | **Pexels** और **Pixabay** (free API keys) | — |
| Background music | Music पेज पर **Add free tracks** (Wikimedia Commons, public domain / CC BY) | — |
| Media storage | आपके server की disk | Cloudflare R2 / S3 |
| Login | पोर्टल का अपना login | Clerk |
| Facebook / Instagram | Meta developer app (मुफ़्त) | — |
| YouTube | Google Cloud OAuth (मुफ़्त) | — |

> **Gemini free tier पर ध्यान दें:** Google free tier में भेजे गए data को अपने products सुधारने में इस्तेमाल कर
> सकता है, और रोज़ की सीमा होती है। ज़्यादा पोस्टें बनानी हों या data private रखना हो, तो paid tier या Ollama लें।
>
> **Ollama** पूरी तरह मुफ़्त और open-source है, पर इसके लिए 8 GB+ RAM चाहिए और CPU पर यह धीमा चलता है।
> Oracle का free ARM server (24 GB) छोटे models (जैसे `llama3.1:8b`, `qwen2.5:7b`) चला सकता है।

---

## कदम 1: Server तैयार करें

1. Ubuntu 22.04 या 24.04 वाला server लें।
2. Firewall / security list में **port 80 और 443** खोलें (Oracle में: VCN → Security List → Ingress rules)।
3. Server पर SSH से login करें और Docker install करें:

```bash
curl -fsSL https://get.docker.com | sudo sh
```

```bash
sudo usermod -aG docker $USER && newgrp docker
```

## कदम 2: Domain को server से जोड़ें

- **मुफ़्त:** [duckdns.org](https://www.duckdns.org) पर login करें, एक नाम लें (जैसे `mystudio`), और उसमें
  अपने server का IP डालें। आपका पता होगा `mystudio.duckdns.org`।
- **अपना domain:** DNS में एक **A record** बनाएँ जो server के IP पर point करे (जैसे `studio.example.com`)।

## कदम 3: Code लाएँ और चालू करें

Repository private है, इसलिए GitHub login चाहिए (GitHub → Settings → Developer settings → Personal access
token, या `gh auth login`)।

```bash
git clone https://github.com/rishu37-ux/Social-Media-Automation.git
```

```bash
cd Social-Media-Automation
```

अपने domain के साथ चालू करें (पहली बार 5–10 मिनट लगते हैं):

```bash
./start.sh mystudio.duckdns.org
```

यह command:
- `.env` बनाता है, जिसमें एक नई encryption key होती है। **`.env` की copy कहीं सुरक्षित रखें**: इसके बिना
  सेव की गई चाबियाँ नहीं पढ़ी जा सकतीं।
- Database, Redis, API, दोनों workers, scheduler, dashboard और Caddy (HTTPS) चालू करता है।
- हर service crash या reboot के बाद अपने-आप फिर चालू होती है।

## कदम 4: Admin account बनाएँ

Browser में `https://mystudio.duckdns.org` खोलें। **जो पहला account बनेगा, वही admin होगा**, इसलिए यह
तुरंत खुद करें।

## कदम 5: "Get started" guide पूरा करें

बाएँ menu में **Get started** खोलें, प्लेटफ़ॉर्म चुनें और कदम पूरे करें। हर कदम में "Save and check" बटन
बताता है कि चाबी ठीक है या नहीं।

1. **AI चुनें:** मुफ़्त के लिए **Gemini** चुनें → [aistudio.google.com/apikey](https://aistudio.google.com/apikey)
   पर "Create API key" → paste → Save and check। (Ollama के लिए: server पर Ollama install करें, model pull
   करें, और Base URL में `http://host.docker.internal:11434/v1` या server का पता दें।)
2. **Media storage:** domain के साथ चल रहा है तो कुछ नहीं करना, media server पर ही रहता है।
3. **Pexels / Pixabay:** दोनों की मुफ़्त key लें ([pexels.com/api](https://www.pexels.com/api/),
   [pixabay.com/api/docs](https://pixabay.com/api/docs/))। एक काफ़ी है, दोनों बेहतर।
4. **Facebook developer app:** [developers.facebook.com/apps](https://developers.facebook.com/apps/) → Create
   App → Business → "Facebook Login for Business" जोड़ें → guide में दिखाया गया **Redirect URL** copy करके
   "Valid OAuth Redirect URIs" में डालें → App ID और App secret पोर्टल में डालें।
   App को **Development mode** में ही रहने दें: अपने Pages के लिए App Review की ज़रूरत नहीं।
5. **Account जोड़ें:** "Connect with Facebook" दबाएँ, Page चुनें, सारी अनुमतियाँ Allow करें।
   - Instagram: account **Professional (Creator/Business)** होना चाहिए और Facebook Page से जुड़ा होना चाहिए।
   - YouTube: Google Cloud में OAuth client बनाएँ (guide में कदम हैं)। जब तक Google का audit नहीं होता,
     डाले गए वीडियो **private** रहते हैं।
6. **Brief:** पेज किस बारे में है, भाषा, और **Audience time zone** (भारत के लिए Asia/Kolkata)।
7. **Goal:** जैसे "10 लाख views, 30 दिन"।
8. **▶ Start:** पहली पोस्टें बनना शुरू।

## कदम 6: Music और Autopilot

- **Music → Add free tracks:** हर mood के लिए मुफ़्त, सही license वाले tracks अपने-आप जुड़ते हैं (कुछ मिनट
  लगते हैं)।
- **Agents & workflow → Autopilot चालू करें:** अब agents हर 30 मिनट में खुद नई पोस्टें बनवाते हैं, fail हुई
  पोस्ट दोबारा भेजते हैं और नतीजों से सीखते हैं।

## Clipper और Carousel

- **Clipper** (बाएँ menu में): अपने लंबे वीडियो या live stream का link दें, या फ़ाइल upload करें। AI सबसे अच्छे
  15–60 सेकंड के पल चुनकर captions वाले खड़े reels बनाता है, और हर reel Approvals में आपका इंतज़ार करती है।
  - सिर्फ़ अपना content या जिसके अधिकार आपके पास हों।
  - YouTube कभी-कभी server से download रोक देता है। तब वीडियो अपने computer पर download करके **Upload a file**
    से डालें।
  - जिस वीडियो में subtitles नहीं हैं, उसके लिए पहली बार speech-recognition model (~500 MB) internet से download
    होता है।
- **Carousel:** Brief में "Carousels" चुनें (Instagram/Facebook)। 5–8 slides वाली पोस्ट बनती है, जो लोग सबसे
  ज़्यादा save और share करते हैं।

## फ़ोन पर alerts और app (मुफ़्त)

- **Telegram alerts:** **System health** पेज पर नीचे दिए 3 कदम करें (@BotFather से bot, उसे Start, @userinfobot से
  chat id)। फिर "Save and send a test message" दबाएँ। पोस्ट fail होने, clips तैयार होने, autopilot रुकने/चालू होने
  और account reconnect की ज़रूरत पर तुरंत message आएगा, और चुने हुए समय पर रोज़ का summary।
- **फ़ोन पर app की तरह:** फ़ोन के Chrome में portal खोलें → ⋮ menu → **Add to Home screen** (iPhone: Safari →
  Share → Add to Home Screen)। Icon बन जाएगा और portal पूरी screen पर app जैसा खुलेगा।
- **AI का रोज़ का बजट:** **AI, voice & video** पेज पर "Daily AI limit" भरें (जैसे 300)। 80% पर Autopilot नई runs
  रोकता है, 100% पर हर AI call रुकती है; आधी रात (UTC) को फिर शुरू। मुफ़्त tier वालों के लिए ज़रूरी।

## रोज़ का काम (5–10 मिनट)

1. **Approvals:** बनी पोस्टें देखें → Approve, या बदलाव माँगें। कई पोस्टें एक साथ चुनकर approve/reject भी कर सकते
   हैं। (शुरू के 1–2 हफ़्ते "Publish without review" बंद रखें।)
   **Content calendar** में पूरे हफ़्ते की पोस्टें दिन और समय के हिसाब से दिखती हैं।
2. **Share kit:** अपने groups में एक क्लिक से share करें।
3. **Dashboard / Funnels / Best times:** देखें क्या चल रहा है।

## Backup (ज़रूरी)

```bash
./backup.sh
```

रोज़ अपने-आप (रात 3 बजे) के लिए `crontab -e` में यह line डालें (path अपना लिखें):

```bash
0 3 * * * cd /home/ubuntu/Social-Media-Automation && ./backup.sh
```

`backups/` folder और `.env` की copy समय-समय पर server से बाहर (अपने computer / Google Drive) रखें।

**Restore** (नए server पर, `.env` वापस रखने के बाद):

```bash
zcat backups/db-XXXX.sql.gz | docker compose exec -T db psql -U studio -d studio
```

## Update करना

```bash
git pull && ./start.sh
```

## कुछ गड़बड़ हो तो

सबसे पहले portal का **System health** पेज खोलें: database, workers, scheduler, AI, disk और accounts की हालत
और हर समस्या का हल वहीं लिखा होता है। Server पर services की हालत:

```bash
docker compose ps
```

Logs देखें (API, agents, publishing):

```bash
docker compose logs -f --tail=100 api worker-agents worker-publish
```

सब फिर से चालू करें:

```bash
docker compose restart
```

- **HTTPS नहीं मिल रहा:** domain का DNS server के IP पर point कर रहा है या नहीं, और port 80/443 खुले हैं या नहीं,
  यह जाँचें। फिर `docker compose logs caddy` देखें।
- **"AI rejected the key":** key दोबारा copy करें। Gemini free tier की रोज़ की सीमा भी हो सकती है।
- **Facebook पर पोस्ट नहीं गई:** पोस्ट का **Activity** log वजह बताता है। Accounts पेज पर "Reconnect" दबाकर
  Page दोबारा जोड़ें।

## Server पर domain के बिना (सिर्फ़ अपने computer पर)

```bash
./start.sh
```

फिर `http://localhost:3000` खोलें। इस तरह पोस्टें बनती और approve होती हैं, पर Facebook/Instagram पर publish
नहीं होतीं, क्योंकि वे आपके computer से वीडियो नहीं ले सकते।
