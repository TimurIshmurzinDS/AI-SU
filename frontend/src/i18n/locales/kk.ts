const kk = {
  common: {
    loading: "Жүктелуде...",
    save: "Сақтау",
    saving: "Сақталуда...",
    cancel: "Бас тарту",
    edit: "Өңдеу",
    delete: "Жою",
    add: "Қосу",
    configure: "Баптау",
    connected: "Қосылған",
    disconnected: "Қосылмаған",
    active: "Белсенді",
    inactive: "Белсенді емес",
    status: "Күйі",
    language: "Тіл",
    theme: "Тақырып",
    light: "Ашық",
    dark: "Қараңғы",
    notSpecified: "Көрсетілмеген",
    notInitialized: "Инициализацияланбаған",
    development: "Әзірлеу",
    success: "Сәтті",
    error: "Қате",
    currentSession: "Ағымдағы сессия",
    close: "Жабу",
    loadError: "Деректерді жүктеу мүмкін болмады.",
    enabled: "Қосулы",
    disabled: "Өшірулі",
  },

  nav: {
    platform: "ПЛАТФОРМА",
    automationSection: "АВТОМАТТАНДЫРУ",
    dashboard: "Басқару панелі",
    dataLake: "Energy Data Lake",
    reports: "Есептер",
    map: "Карта",
    weather: "Weather forecast",
    agents: "AI агенттері",
    analytics: "Аналитика",
    automation: "Автоматтандыру",
    settings: "Баптаулар",
    about: "Жоба туралы",
  },

  topbar: {
    product: "AI-SU",
    synced: "Деректер синхрондалды",
    systemOperational: "Жүйе қалыпты жұмыс істеуде",
    allServicesAvailable: "Барлық сервистер қолжетімді",
  },

  userMenu: {
    profile: "Профиль",
    openAccount: "Есептік жазбаны ашу",
    settings: "Баптаулар",
    themeAndSettings: "Тақырып пен параметрлер",
    signOut: "Шығу",
    endSession: "Сеансты аяқтау",
    ariaLabel: "Пайдаланушы мәзірі",
    defaultUser: "AI-Su пайдаланушысы",
  },

  themeToggle: {
    enableDark: "Қараңғы тақырыпты қосу",
    enableLight: "Ашық тақырыпты қосу",
    dark: "Қараңғы тақырып",
    light: "Ашық тақырып",
  },

  auth: {
    login: {
      eyebrow: "ГИДРОЛОГИЯ ЖӘНЕ ЭНЕРГЕТИКАЛЫҚ ТАЛДАУ",
      title:
        "Су ресурстарын талдаудың интеллектуалды платформасы",
      description:
        "Гидрологиялық карталар, бақылаулар, болжамдар және энергетикалық деректер бір талдау кеңістігінде.",
      dataLakeTitle: "Energy Data Lake",
      dataLakeDescription:
        "Су және энергетикалық деректердің бірыңғай кеңістігі",
      agentsTitle: "AI агенттері",
      agentsDescription:
        "Интеллектуалды талдау, автоматтандыру және ұсыныстар",
      hitlTitle: "Human-in-the-Loop",
      hitlDescription:
        "AI шешімдері сараптамалық тексеруден өтеді",
      formTitle: "Платформаға кіру",
      formDescription:
        "AI-Su есептік жазбасын пайдаланыңыз.",
      email: "Email",
      password: "Құпиясөз",
      emailPlaceholder: "name@organization.kz",
      passwordPlaceholder: "Құпиясөзді енгізіңіз",
      remember: "Мені есте сақтау",
      forgot: "Құпиясөзді ұмыттыңыз ба?",
      submit: "Кіру",
      submitting: "Кіру орындалуда...",
      noAccount: "Есептік жазбаңыз жоқ па?",
      register: "Тіркелу",
      emailRequired: "Email енгізіңіз.",
      passwordRequired: "Құпиясөзді енгізіңіз.",
      loginError: "Кіру орындалмады.",
      checking: "Авторизация тексерілуде...",
    },

    recovery: {
      brandTitle: "Қолжетімділікті қауіпсіз қалпына келтіру",
      brandDescription:
        "Бір реттік сілтеме алып, AI-Su тіркелгісіне жаңа құпиясөз орнатыңыз.",
      forgotTitle: "Құпиясөзді қалпына келтіру",
      forgotDescription: "Тіркелу кезінде пайдаланылған email мекенжайын енгізіңіз.",
      emailRequired: "Email енгізіңіз.",
      send: "Сілтеме алу",
      sending: "Жіберілуде...",
      sent:
        "Егер осы email-мен тіркелгі бар болса, қалпына келтіру нұсқаулары жіберілді.",
      openDevelopmentLink: "Жергілікті сілтемені ашу",
      developmentNote:
        "Жергілікті әзірлеу режимі: жұмыс ортасында бұл сілтеме email арқылы жіберіледі.",
      requestError: "Құпиясөзді қалпына келтіру сұрауын жіберу мүмкін болмады.",
      backToLogin: "Кіруге оралу",
      resetTitle: "Жаңа құпиясөз",
      resetDescription: "Кемінде 12 таңбадан тұратын жаңа құпиясөз орнатыңыз.",
      newPassword: "Жаңа құпиясөз",
      confirmPassword: "Құпиясөзді қайталаңыз",
      passwordPlaceholder: "Кемінде 12 таңба",
      confirmPlaceholder: "Құпиясөзді қайта енгізіңіз",
      invalidLink: "Қалпына келтіру сілтемесі жарамсыз.",
      passwordLength: "Құпиясөз кемінде 12 таңбадан тұруы керек.",
      passwordMismatch: "Құпиясөздер сәйкес келмейді.",
      save: "Жаңа құпиясөзді сақтау",
      saving: "Сақталуда...",
      resetError: "Құпиясөзді өзгерту мүмкін болмады.",
      resetSuccess: "Құпиясөз сәтті өзгертілді. Енді жүйеге кіруге болады.",
      signIn: "Кіруге өту",
    },

    register: {
      eyebrow: "ЕСЕПТІК ЖАЗБА ҚҰРУ",
      title: "Есептік жазба құру",
      description:
        "Energy Data Lake, AI агенттері, аналитика және болашақ автоматтандыру платформасына қол жеткізіңіз.",
      formTitle: "Тіркелу",
      formDescription:
        "AI-Su есептік жазбасын құрыңыз.",
      fullName: "Толық аты-жөні",
      fullNamePlaceholder: "Пайдаланушы аты",
      email: "Email",
      password: "Құпиясөз",
      passwordPlaceholder: "Кемінде 8 таңба",
      submit: "Есептік жазба құру",
      submitting: "Құрылуда...",
      haveAccount: "Есептік жазбаңыз бар ма?",
      login: "Кіру",
      required: "Email және құпиясөзді енгізіңіз.",
      error: "Тіркелу қатесі.",
    },
  },

  profile: {
    eyebrow: "ЕСЕПТІК ЖАЗБА",
    title: "Пайдаланушы профилі",
    description:
      "Жеке ақпаратты, интеграцияларды және AI-Su платформасына қолжетімділікті басқару.",

    editProfile: "Профильді өңдеу",
    email: "Email",
    organization: "Ұйым",
    role: "Рөл",
    position: "Лауазым",
    phone: "Телефон",
    userId: "Пайдаланушы ID",
    fullName: "Толық аты-жөні",
    loading: "Профиль жүктелуде...",
    defaultUser: "AI-Su пайдаланушысы",

    saveSuccess: "Профиль сәтті сақталды.",
    loadError: "Профиль деректерін жүктеу мүмкін болмады.",
    saveError: "Профильді сақтау мүмкін болмады.",

    credentials: {
      loading: "Кілттер жүктелуде…",
      loadError: "Кілттерді жүктеу мүмкін болмады.",
      retry: "Қайта көру",

      title: "API кілттері",
      description:
        "Anthropic Claude үшін шифрланған жеке API кілті.",
      empty: "API кілттері әлі қосылмаған.",
      add: "Кілт қосу",
      provider: "Провайдер",
      name: "Атауы",
      namePlaceholder: "Claude Production",
      secret: "API кілті",
      secretPlaceholder: "sk-...",
      save: "Кілтті сақтау",
      encrypting: "Шифрлануда...",
      saved: "API кілті шифрланып сақталды.",
      deleted: "API кілті жойылды.",
      deleteConfirm: "Осы API кілті жойылсын ба?",
      required:
        "Провайдерді, атауды және API кілтті көрсету қажет.",
      saveError: "Кілтті сақтау мүмкін болмады.",
      deleteError: "Кілтті жою мүмкін болмады.",
    },
    security: {
      title: "Қауіпсіздік",
      description: "Есептік жазба құпиясөзін өзгерту.",
      change: "Құпиясөзді өзгерту",
      current: "Ағымдағы құпиясөз",
      currentPlaceholder: "Ағымдағы құпиясөзді енгізіңіз",
      next: "Жаңа құпиясөз",
      nextPlaceholder: "Кемінде 12 таңба",
      confirm: "Жаңа құпиясөзді растаңыз",
      confirmPlaceholder: "Жаңа құпиясөзді қайталаңыз",
      save: "Құпиясөзді сақтау",
      tooShort: "Жаңа құпиясөз кемінде 12 таңбадан тұруы керек.",
      mismatch: "Жаңа құпиясөз бен растау сәйкес келмейді.",
      same: "Жаңа құпиясөз ағымдағы құпиясөзден өзгеше болуы керек.",
      changed: "Құпиясөз сәтті өзгертілді.",
      changeError: "Құпиясөзді өзгерту мүмкін болмады.",
    },
  },

  settings: {
    eyebrow: "ПЛАТФОРМА",
    title: "Баптаулар",
    description:
      "Интерфейс, қауіпсіздік, хабарландырулар және интеграция баптаулары.",
    saveChanges: "Өзгерістерді сақтау",
    saved: "Баптаулар сәтті сақталды.",
    loadError: "Баптауларды жүктеу мүмкін болмады.",
    saveError: "Баптауларды сақтау мүмкін болмады.",

    appearance: {
      title: "Сыртқы көрініс",
      description: "Платформаның сыртқы көрінісін баптау.",
      theme: "Тақырып",
      themeDescription: "Ашық / қараңғы интерфейс",
    },

    notifications: {
      title: "Хабарландырулар",
      description: "Жүйелік хабарландыруларды басқару.",
      critical: "Маңызды ескертулер",
      criticalDescription:
        "Апаттық және апат алдындағы оқиғалар",
      agents: "AI агент оқиғалары",
      agentsDescription:
        "Талдаудың аяқталуы және жаңа ұсыныстар",
    },

    security: {
      title: "Қауіпсіздік",
      description:
        "Есептік жазба қауіпсіздік баптаулары.",
      password: "Құпиясөз",
      passwordDescription:
        "Пайдаланушы құпиясөзін өзгерту",
      changePassword: "Құпиясөзді өзгерту",
      sessions: "Белсенді сессиялар",
      sessionsDescription:
        "JWT сессияларын басқару",
      currentPlaceholder: "Ағымдағы құпиясөз",
      newPlaceholder: "Жаңа құпиясөз (кемінде 12 таңба)",
      changed: "Құпиясөз өзгертілді",
      changeError: "Құпиясөзді өзгерту мүмкін болмады",
    },

    integrations: {
      title: "Интеграциялар",
      description: "Сыртқы платформалар мен сервистер.",
      aiProviders: "AI провайдерлері",
      aiProvidersDescription:
        "Anthropic Claude",
      credentialsProfile: "Профильдегі credentials",
      agentModelTitle: "AI агенттерінің моделі",
      agentModelDescription: "Провайдер, жоба немесе жеке кілт және қолжетімді модель",
      projectCredential: "Жоба кілті (.env)",
      getModels: "Модельдерді алу",
      modelId: "Модель ID",
      llmReady: "LLM қосылған",
      llmAuthError: "LLM провайдерінде авторизация қатесі. Баптаулардағы API кілтін тексеріңіз.",
      modelUnavailable: "Кілт қабылданды, бірақ таңдалған модель қолжетімсіз. Модельдер тізімін алып, қолжетімді модельді таңдаңыз.",
      credentialSource: "кілт көзі",
      personal: "жеке",
      project: "жоба .env",
      modelsError: "Модельдерді алу мүмкін болмады",
    },

    platform: {
      title: "Платформа",
      description:
        "AI-Su жүйелік баптаулары.",
      language: "Тіл",
      languageDescription:
        "Платформа интерфейсінің тілі",
      environment: "Орта",
      environmentDescription:
        "Қолданбаның ағымдағы ортасы",
    },

    advanced: {
      title: "Кеңейтілген",
      description:
        "Платформаның кеңейтілген баптаулары.",
      backend: "API backend",
      backendDescription: "AI-Su REST API",
      storage: "Есептік жазба баптауларын сақтау",
      storageDescription:
        "PostgreSQL-де тұрақты сақтау",
    },
  },

  placeholders: {
    dataLakeTitle: "Energy Data Lake",
    dataLakeDescription:
      "Деректер көздері, деректер жиынтықтары, құжаттар және Knowledge Graph.",
    analyticsTitle: "Энергетикалық аналитика",
    analyticsDescription:
      "Болжау, талдау және аномалияларды анықтау.",
    automationTitle: "Автоматтандыру",
    automationDescription:
      "AI workflow және автоматтандыру конструкторы.",
  },
};

export default kk;
