import RotaListe from "./RotaListe";
import RotaTercihleri from "./RotaTercihleri";
import { getT } from "@/lib/i18n/server";

export default async function RotaSayfasi() {
  const { t } = await getT();
  return (
    <div className="prose">
      <h1>{t("Öğrenme Rotası")}</h1>
      <p className="sub">{t("Sınavına kalan süreyi, günlük çalışma süreni ve hedefini sen seç; sistem sana adım adım bir yol haritası çıkarsın.")}</p>
      <RotaListe />
      <h2>{t("Hatırlatma ve araştırma ayarları")}</h2>
      <RotaTercihleri />
    </div>
  );
}
