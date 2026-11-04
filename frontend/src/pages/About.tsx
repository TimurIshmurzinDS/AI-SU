import { ArrowDownToLine } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import "./About.css";

const COPY = {
  ru: {
    title: "О проекте", intro: "Исследовательская и прикладная платформа для работы с данными о водных ресурсах и энергетике Казахстана.",
    navigation: "Разделы страницы", about: "О платформе", research: "Данные и методы", materials: "Научные материалы", team: "Команда", contacts: "Сотрудничество и контакты",
    aboutText: "AI-Su объединяет карту, каталог данных и аналитические инструменты в одной рабочей среде.",
    researchText: "Каталог помогает изучить доступные наборы данных и их источники. Отчёты содержат результаты анализа; при работе с ними важно учитывать источники и ограничения данных.",
    materialsText: "Научные статьи и материалы будут добавлены после предоставления.", developer: "Сениор разработчик", decision: "CEO", contactText: "Контактные данные для сотрудничества и связи с командой будут опубликованы после согласования.", lake: "Каталог данных", reports: "Отчёты",
  },
  kk: {
    title: "Жоба туралы", intro: "Қазақстанның су ресурстары мен энергетикасы туралы деректермен жұмыс істеуге арналған зерттеу және қолданбалы платформа.",
    navigation: "Бет бөлімдері", about: "Платформа туралы", research: "Деректер мен әдістер", materials: "Ғылыми материалдар", team: "Жоба тобы", contacts: "Ынтымақтастық және байланыс",
    aboutText: "AI-Su картаны, деректер каталогын және талдау құралдарын бір жұмыс ортасында біріктіреді.",
    researchText: "Каталог қолжетімді деректер жиынтықтары мен олардың көздерін зерттеуге көмектеседі. Есептерде талдау нәтижелері берілген; олармен жұмыс істегенде деректер көздері мен шектеулерін ескеру маңызды.",
    materialsText: "Ғылыми мақалалар мен материалдар ұсынылғаннан кейін қосылады.", developer: "Аға әзірлеуші", decision: "CEO", contactText: "Ынтымақтастық және командамен байланыс деректері келісілгеннен кейін жарияланады.", lake: "Деректер каталогы", reports: "Есептер",
  },
  en: {
    title: "About the project", intro: "A research and applied platform for working with data on Kazakhstan's water resources and energy.",
    navigation: "Page sections", about: "About the platform", research: "Data and methods", materials: "Research materials", team: "Project team", contacts: "Cooperation and contacts",
    aboutText: "AI-Su brings the map, data catalogue and analytical tools together in one working environment.",
    researchText: "Explore available datasets and their sources in the catalogue. Reports contain analysis results; consider the sources and limitations of the data when using them.",
    materialsText: "Research articles and materials will be added when provided.", developer: "Senior Developer", decision: "CEO", contactText: "Contact details for cooperation and reaching the team will be published once agreed.", lake: "Data catalogue", reports: "Reports",
  },
} as const;

type TeamMember = { name: string; initials: string; role: "developer" | "decision"; photoSrc?: string };

const TEAM: TeamMember[] = [
  { name: "\u0410\u0441\u0435\u043b\u044c \u041e\u0441\u043f\u0430\u043d", initials: "\u0410\u041e", role: "decision" },
  { name: "\u0418\u0448\u043c\u0443\u0440\u0437\u0438\u043d \u0422\u0438\u043c\u0443\u0440", initials: "\u0418\u0422", role: "developer" },
];

function Portrait({ member }: { member: TeamMember }) {
  const [failed, setFailed] = useState(false);
  return <div className="about-portrait">{member.photoSrc && !failed ? <img src={member.photoSrc} alt="" onError={() => setFailed(true)} /> : <span aria-hidden="true">{member.initials}</span>}</div>;
}

export default function About() {
  const { i18n } = useTranslation();
  const language = (i18n.resolvedLanguage || i18n.language || "ru").slice(0, 2);
  const copy = COPY[language === "kk" ? "kk" : language === "en" ? "en" : "ru"];
  const docs = language === "kk" ? { heading: "Жоба құжаттары", specification: "Техникалық сипаттама (PDF)", guide: "Пайдаланушы нұсқаулығы (PDF)", pending: "Құжаттар дайындалуда." }
    : language === "en" ? { heading: "Project documents", specification: "Technical specification (PDF)", guide: "User guide (PDF)", pending: "Documents are being prepared." }
    : { heading: "Документы проекта", specification: "Техническая спецификация (PDF)", guide: "Руководство пользователя (PDF)", pending: "Документы готовятся." };
  const availableDocuments = ["/documents/ai-su-specification.pdf", "/documents/ai-su-user-guide.pdf"];
  const sections = [["about", copy.about], ["research", copy.research], ["materials", copy.materials], ["team", copy.team], ["contacts", copy.contacts]] as const;
  return (
    <div className="about-page">
      <header className="about-header">
        <div><h1>{copy.title}</h1><p className="about-intro">{copy.intro}</p></div>
      </header>
      <div className="about-layout">
        <nav className="about-index" aria-label={copy.navigation}>
          <span className="about-index-label">{copy.navigation}</span>
          {sections.map(([id, label]) => <a href={`#${id}`} key={id}>{label}</a>)}
        </nav>
        <div className="about-content">
          <section id="about" aria-labelledby="about-heading">
            <div className="about-section-heading"><h2 id="about-heading">{copy.about}</h2></div>
            <p className="about-lead">{copy.aboutText}</p>
          </section>
          <section id="research" aria-labelledby="research-heading">
            <div className="about-section-heading"><h2 id="research-heading">{copy.research}</h2></div>
            <div><p>{copy.researchText}</p><div className="about-links"><Link to="/data-lake">{copy.lake}</Link><Link to="/reports">{copy.reports}</Link></div></div>
          </section>
          <section id="materials" aria-labelledby="materials-heading">
            <div className="about-section-heading"><h2 id="materials-heading">{copy.materials}</h2></div>
            <div><p className="about-pending">{copy.materialsText}</p><div className="about-documents"><h3>{docs.heading}</h3>{availableDocuments.map((path) => <a className="about-document" href={path} download key={path}><span>{path.includes("specification") ? docs.specification : docs.guide}</span><ArrowDownToLine size={18} aria-hidden="true" /></a>)}</div></div>
          </section>
          <section id="team" aria-labelledby="team-heading">
            <div className="about-section-heading"><h2 id="team-heading">{copy.team}</h2></div>
            <div className="about-team">{TEAM.map((member) => <article className="about-person" key={member.name}>
              <Portrait member={member} />
              <div className="about-person-details"><h3>{member.name}</h3><p>{copy[member.role]}</p></div>
            </article>)}</div>
          </section>
          <section id="contacts" aria-labelledby="contacts-heading">
            <div className="about-section-heading"><h2 id="contacts-heading">{copy.contacts}</h2></div>
            <p>{copy.contactText}</p>
          </section>
        </div>
      </div>
    </div>
  );
}
