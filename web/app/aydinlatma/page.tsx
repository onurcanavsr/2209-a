import { SITE_ADI, VERI_SORUMLUSU, ILETISIM } from "@/lib/site";
import { getLang } from "@/lib/i18n/server";

// Metni değiştirirken gerçek sistem davranışıyla (sağlayıcılar, saklama süreleri) uyumlu tutun.
// İngilizce metin Türkçe metnin çevirisidir; Türkçe sürüm esastır.
export default async function Aydinlatma() {
  return (await getLang()) === "en" ? <AydinlatmaEn /> : <AydinlatmaTr />;
}

function AydinlatmaTr() {
  return (
    <article className="prose">
      <h1>Kişisel Verilerin Korunması Aydınlatma Metni</h1>
      <p>6698 sayılı Kişisel Verilerin Korunması Kanunu (KVKK) m.10 kapsamında, {SITE_ADI} platformunu kullanırken kişisel verilerinizin nasıl işlendiği hakkında sizi bilgilendiriyoruz.</p>
      <h2>1. Veri sorumlusu</h2>
      <p>{VERI_SORUMLUSU}. İletişim: {ILETISIM}. Platform, bir TÜBİTAK 2209-A üniversite öğrencileri araştırma projesi kapsamında geliştirilmektedir.</p>
      <h2>2. İşlenen veriler</h2>
      <ul>
        <li>Hesap bilgileri: e-posta adresi, parola (yalnızca geri döndürülemez şekilde karıştırılmış olarak)</li>
        <li>Yüklediğiniz belgelerden ve bağlantısını verdiğiniz YouTube videolarından çıkarılan metin, ürettiğimiz özet, soru-cevap ve sınav içerikleri</li>
        <li>Kullanım kayıtları: işlem türü ve zamanı, kullanım miktarı, hata kayıtları</li>
        <li>Teknik veriler: IP adresi, tarayıcı bilgisi (güvenlik amacıyla)</li>
        <li>İletişim formu: ad soyad, e-posta adresi ve mesajınız</li>
      </ul>
      <p>Bu veriler; kayıt ve giriş ekranları, iletişim formu, belge ve video yüklemeleri, mikrofon (yalnızca sesli komutu kullanırsanız) ve sunucu kayıtları aracılığıyla elektronik ortamda, kısmen veya tamamen otomatik yollarla toplanır.</p>
      <h2>3. İşleme amaçları ve hukuki sebepler</h2>
      <p>Verileriniz; hesabınızı yönetmek, özetleme, sesli okuma ve sınav hizmetlerini sunmak, hizmet güvenliğini ve kötüye kullanımın önlenmesini sağlamak ve kullanım sınırlarını uygulamak amacıyla işlenir. Hukuki sebepler: sözleşmenin kurulması ve ifası, meşru menfaat ve gerektiğinde açık rızanızdır.</p>
      <h2>4. Verilerin aktarıldığı taraflar</h2>
      <p>Hizmetin sağlanması için aşağıdaki hizmet sağlayıcılar kullanılmaktadır. Bu nedenle verileriniz yurt dışına aktarılabilir:</p>
      <ul>
        <li>Barındırma: OVHcloud (Almanya)</li>
        <li>Veritabanı ve kimlik doğrulama: Supabase (bulut altyapısı)</li>
        <li>Yapay zekâ işleme: Anthropic (ABD). Özet ve soru üretimi için belge metniniz bu sağlayıcıya iletilir.</li>
        <li>Sesli okuma: Microsoft seslendirme hizmetleri (Edge veya Azure). Okunacak metin bu hizmete iletilir.</li>
        <li>Sesli komut (konuşmayı metne çevirme): OpenAI (ABD)</li>
        <li>YouTube transkripti: YouTube (Google), yalnızca video bağlantısı eklerseniz</li>
        <li>E-posta gönderimi: Brevo (giriş kodu, hatırlatma ve iletişim formu e-postaları)</li>
      </ul>
      <p>Yurt dışına aktarım KVKK m.9 hükümlerine tabidir. Aktarımın dayanağı hakkında bilgi almak için {ILETISIM} adresine yazabilirsiniz.</p>
      <h2>4.1. Sesli komut</h2>
      <p>Sesli komut özelliğini kullandığınızda mikrofon kaydınız yalnızca birkaç saniyelik komutu anlamak için sunucumuza ve konuşma tanıma hizmetine iletilir. Çalışma alanındaki belge adlarını doğru tanıyabilmek için, adı geçen belgelerinizin başlıkları (dosya adları) kayıtla birlikte tanıma hizmetine ipucu olarak iletilir. Kaydınız sunucumuzda diske yazılmaz ve komut metni günlüklere kaydedilmez; yalnızca günlük kullanım sayısı tutulur. Mikrofon izni tarayıcınızdan verilir ve istediğiniz zaman geri alınabilir. Özelliği kullanmak zorunda değilsiniz; tüm işlemler düğme ve klavyeyle de yapılabilir.</p>
      <p>“Sesle uyandırma” özelliğini siz açarsanız (varsayılan olarak kapalıdır), açık kaldığı sürece mikrofonunuz sürekli dinlenir. Ses tarayıcınızda işlenir; yalnızca “Hey Asistan” cümlesi uzunluğundaki kısa konuşma parçaları, uyandırma cümlesini aramak için sunucumuza ve konuşma tanıma hizmetine iletilir. Sessizlik ve uzun konuşmalar gönderilmez; gönderilen parçalar diske yazılmaz ve metinleri günlüklere kaydedilmez. Özelliği istediğiniz an kapatabilirsiniz; açıkken ekranda “Mikrofon açık” göstergesi görünür. “Sesli yanıt” açıksa yanıt metinleri seslendirilmek üzere seslendirme hizmetine iletilir.</p>
      <h2>4.2. YouTube bağlantısı</h2>
      <p>Bir YouTube bağlantısı eklediğinizde sunucumuz, videonun herkese açık altyazısını (transkript) YouTube&apos;dan alır ve metni belge olarak hesabınıza kaydeder. Video dosyası indirilmez ve saklanmaz. YouTube&apos;a altyazıyı almak için videonun kimliği ve sunucumuzun IP adresi iletilir; bağlantı adresiniz başka bir amaçla kullanılmaz.</p>
      <h2>5. Saklama süresi</h2>
      <p>Yüklediğiniz özgün dosyalar, metin çıkarıldıktan sonra saklanmaz. Metin, özet ve sınav verileri hesabınız açık olduğu sürece saklanır; hesabınızı sildiğinizde bu veriler silinir. Üretilen ses dosyaları en son kullanımdan itibaren 14 gün saklanır. Giriş doğrulama kodu 10 dakika geçerlidir; doğrulanmış oturum kaydı 30 gün geçerlidir. Güvenlik kayıtları, hizmet güvenliği için gerekli olduğu süre boyunca saklanır. İletişim formuyla gönderdikleriniz veritabanına kaydedilmez, e-posta olarak iletilir ve talebiniz sonuçlanana kadar saklanır.</p>
      <h2>6. Haklarınız</h2>
      <p>KVKK m.11 uyarınca; verilerinizin işlenip işlenmediğini öğrenme, işlenmişse bilgi talep etme, işlenme amacını ve amacına uygun kullanılıp kullanılmadığını öğrenme, yurt içinde veya yurt dışında aktarıldığı üçüncü kişileri bilme, eksik veya yanlış işlenmişse düzeltilmesini isteme, silinmesini veya yok edilmesini isteme, bu işlemlerin aktarılan üçüncü kişilere bildirilmesini isteme, münhasıran otomatik sistemlerle analiz sonucu aleyhinize bir sonucun ortaya çıkmasına itiraz etme ve kanuna aykırı işleme nedeniyle zarara uğramanız halinde zararın giderilmesini talep etme haklarına sahipsiniz.</p>
      <p>Hesabınızı ve verilerinizi &quot;Hesabım&quot; sayfasından kendiniz silebilirsiniz. Diğer talepleriniz için {ILETISIM} adresine, sistemde kayıtlı e-posta adresinizden yazabilirsiniz. Başvurunuz en geç 30 gün içinde yanıtlanır. Başvurunuz reddedilirse, yanıtı yetersiz bulursanız veya süresinde yanıt verilmezse Kişisel Verileri Koruma Kurulu&apos;na şikâyette bulunabilirsiniz.</p>
      <h2>7. Önemli uyarı</h2>
      <p>Başkalarına ait kişisel veri veya gizli bilgi içeren belgeleri yüklemeyiniz.</p>
    </article>
  );
}

function AydinlatmaEn() {
  return (
    <article className="prose" lang="en">
      <h1>Personal Data Protection Privacy Notice</h1>
      <p>Under Article 10 of the Turkish Personal Data Protection Law No. 6698 (KVKK), we inform you about how your personal data is processed when you use the {SITE_ADI} platform.</p>
      <h2>1. Data controller</h2>
      <p>{VERI_SORUMLUSU}. Contact: {ILETISIM}. The platform is being developed as part of a TÜBİTAK 2209-A university student research project.</p>
      <h2>2. Data we process</h2>
      <ul>
        <li>Account information: email address and password (only in irreversibly hashed form)</li>
        <li>Text extracted from the documents you upload and the YouTube videos whose links you provide, and the summaries, Q&amp;A and quiz content we generate</li>
        <li>Usage records: type and time of operations, usage amounts, error logs</li>
        <li>Technical data: IP address and browser information (for security purposes)</li>
        <li>Contact form: your name, email address and message</li>
      </ul>
      <p>This data is collected electronically, by wholly or partly automated means, through the sign-up and sign-in screens, the contact form, document and video uploads, the microphone (only if you use voice commands) and server logs.</p>
      <h2>3. Purposes of processing and legal grounds</h2>
      <p>Your data is processed to manage your account, to provide the summarizing, read-aloud and quiz services, to keep the service secure and prevent abuse, and to enforce usage limits. Legal grounds: establishment and performance of a contract, legitimate interest and, where necessary, your explicit consent.</p>
      <h2>4. Parties to whom data is transferred</h2>
      <p>The following service providers are used to provide the service. For this reason your data may be transferred abroad:</p>
      <ul>
        <li>Hosting: OVHcloud (Germany)</li>
        <li>Database and authentication: Supabase (cloud infrastructure)</li>
        <li>AI processing: Anthropic (USA). Your document text is sent to this provider to generate summaries and answers.</li>
        <li>Read-aloud: Microsoft speech services (Edge or Azure). The text to be read is sent to this service.</li>
        <li>Voice commands (speech-to-text): OpenAI (USA)</li>
        <li>YouTube transcript: YouTube (Google), only if you add a video link</li>
        <li>Email delivery: Brevo (sign-in code, reminder and contact form emails)</li>
      </ul>
      <p>Transfers abroad are subject to Article 9 of the KVKK. For information on the basis of a transfer you can write to {ILETISIM}.</p>
      <h2>4.1. Voice commands</h2>
      <p>When you use the voice command feature, your microphone recording is sent to our server and to the speech recognition service only to understand a command of a few seconds. To recognize the document names in the workspace correctly, the titles (file names) of your documents are sent to the recognition service as hints along with the recording. Your recording is not written to disk on our server and the command text is not recorded in logs; only the daily usage count is kept. Microphone permission is granted from your browser and can be withdrawn at any time. You do not have to use the feature; everything can also be done with buttons and the keyboard.</p>
      <p>If you turn on “Voice wake-up” (it is off by default), your microphone is listened to continuously while it stays on. Audio is processed in your browser; only short speech clips about the length of the wake phrase “Hey Assistant” are sent to our server and to the speech recognition service to look for that phrase. Silence and long speech are not sent; the clips sent are not written to disk and their text is not recorded in logs. You can turn it off at any time; a “Microphone on” indicator is shown while it is on. If “Spoken replies” is on, reply texts are sent to the text-to-speech service to be read aloud.</p>
      <h2>4.2. YouTube link</h2>
      <p>When you add a YouTube link, our server retrieves the video's publicly available captions (transcript) from YouTube and saves the text as a document in your account. The video file is not downloaded or stored. The video ID and our server's IP address are sent to YouTube to retrieve the captions; your link is not used for any other purpose.</p>
      <h2>5. Retention period</h2>
      <p>The original files you upload are not kept after the text has been extracted. Text, summary and quiz data are kept as long as your account is open; they are deleted when you delete your account. Generated audio files are kept for 14 days after their last use. The sign-in code is valid for 10 minutes; a verified session record is valid for 30 days. Security logs are kept as long as needed for service security. What you send through the contact form is not stored in the database; it is delivered by email and kept until your request is resolved.</p>
      <h2>6. Your rights</h2>
      <p>Under Article 11 of the KVKK you have the right to learn whether your data is processed, to request information about it, to learn the purpose of processing and whether it is used accordingly, to know the third parties in Turkey or abroad to whom it is transferred, to request correction, deletion or destruction, to request that these actions be notified to those third parties, to object to a result against you arising solely from automated analysis, and to claim compensation for damage caused by unlawful processing.</p>
      <p>You can delete your account and data yourself from the “My account” page. For other requests write to {ILETISIM} from the email address registered in the system. Requests are answered within 30 days at the latest. If your request is refused, the answer is insufficient or no answer is given in time, you may complain to the Personal Data Protection Board.</p>
      <h2>7. Important warning</h2>
      <p>Do not upload documents that contain other people's personal data or confidential information.</p>
    </article>
  );
}
