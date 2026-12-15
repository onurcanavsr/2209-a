/** E-posta 2FA'nın arayüz kapısı. GERÇEK güvenlik API'dedir (doğrulanmamış oturum hiçbir veriye erişemez); buradaki kapı
 *  yalnızca kullanıcıyı doğru sayfaya yönlendirir. Doğrulama bitince `yz_2fa` çerezine oturum kimliği yazılır (/auth/2fa-tamam);
 *  middleware çerezdeki kimliği jetondakiyle karşılaştırır. */
export const IKI_ADIM_ACIK = process.env.NEXT_PUBLIC_EMAIL_2FA === "true";
export const IKI_ADIM_CEREZ = "yz_2fa";
export const DOGRULAMA_YOLU = "/dogrulama";
export const CEREZ_GUN = 30;   // api: EMAIL_2FA_SESSION_DAYS ile aynı tutun (farklıysa API belirleyicidir)

// Doğrulanmamış ama giriş yapmış kullanıcının görebildiği yollar
const SERBEST = ["/dogrulama", "/auth/cikis", "/auth/2fa-tamam", "/auth/callback", "/parola-yenile", "/aydinlatma", "/kullanim-sartlari", "/iletisim"];

/** Giriş yapmış kullanıcı doğrulama sayfasına yönlendirilmeli mi? */
export function dogrulamaGerekli(path: string, girisYapti: boolean, dogrulandi: boolean, acik = IKI_ADIM_ACIK): boolean {
  if (!acik || !girisYapti || dogrulandi) return false;
  return !SERBEST.some((p) => path === p || path.startsWith(p + "/"));
}
