/** Derleme zamanı bayrağı (NEXT_PUBLIC_ROADMAP): kapalıyken menüde ve belge sayfasında rota bağlantısı görünmez.
 *  Gerçek kapı API'dedir (ROADMAP_ENABLED=false iken uç noktalar 404 döner). */
export const ROTA_ACIK = process.env.NEXT_PUBLIC_ROADMAP === "true";
