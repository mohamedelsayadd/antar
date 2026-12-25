import { useState } from "react";
import { Button, Card } from "../fields";
import { useLanguage } from "../i18n";

export function Uninstall() {
  const { t } = useLanguage();
  const [isOpen, setIsOpen] = useState(false);
  return (
    <Card title={t("uninstall.title")}>
      <p>{t("uninstall.text")}</p>
      {isOpen ? (
        <>
          <p>{t("uninstall.how")}</p>
          <bdi dir="ltr" className="block rounded bg-slate-100 p-2 font-mono">
            antar uninstall
          </bdi>
        </>
      ) : (
        <Button look="plain" onClick={() => setIsOpen(true)}>
          {t("uninstall.show")}
        </Button>
      )}
    </Card>
  );
}
