const en = {
  common: {
    loading: "Loading...",
    save: "Save",
    saving: "Saving...",
    cancel: "Cancel",
    edit: "Edit",
    delete: "Delete",
    add: "Add",
    configure: "Configure",
    connected: "Connected",
    disconnected: "Not connected",
    active: "Active",
    inactive: "Inactive",
    status: "Status",
    language: "Language",
    theme: "Theme",
    light: "Light",
    dark: "Dark",
    notSpecified: "Not specified",
    notInitialized: "Not initialized",
    development: "Development",
    success: "Success",
    error: "Error",
    currentSession: "Current session",
    close: "Close",
    loadError: "Unable to load data.",
    enabled: "Enabled",
    disabled: "Disabled",
  },

  nav: {
    platform: "PLATFORM",
    automationSection: "AUTOMATION",
    dashboard: "Dashboard",
    dataLake: "Energy Data Lake",
    reports: "Reports",
    map: "Map",
    weather: "Weather forecast",
    agents: "AI Agents",
    analytics: "Analytics",
    automation: "Automation",
    settings: "Settings",
    about: "About",
  },

  topbar: {
    product: "AI-SU",
    synced: "Data synced",
    systemOperational: "System operational",
    allServicesAvailable: "All services available",
  },

  userMenu: {
    profile: "Profile",
    openAccount: "Open account",
    settings: "Settings",
    themeAndSettings: "Theme and preferences",
    signOut: "Sign out",
    endSession: "End session",
    ariaLabel: "User menu",
    defaultUser: "AI-Su User",
  },

  themeToggle: {
    enableDark: "Enable dark theme",
    enableLight: "Enable light theme",
    dark: "Dark theme",
    light: "Light theme",
  },

  auth: {
    login: {
      eyebrow: "HYDROLOGY AND ENERGY INTELLIGENCE",
      title:
        "Water resources intelligence platform",
      description:
        "Hydrology maps, observations, forecasts, and energy data in one analytical workspace.",
      dataLakeTitle: "Energy Data Lake",
      dataLakeDescription:
        "Unified water and energy data workspace",
      agentsTitle: "AI Agents",
      agentsDescription:
        "Intelligent analysis, automation, and recommendations",
      hitlTitle: "Human-in-the-Loop",
      hitlDescription:
        "AI decisions pass expert review",
      formTitle: "Sign in",
      formDescription:
        "Use your AI-Su account.",
      email: "Email",
      password: "Password",
      emailPlaceholder: "name@organization.kz",
      passwordPlaceholder: "Enter password",
      remember: "Remember me",
      forgot: "Forgot password?",
      submit: "Sign in",
      submitting: "Signing in...",
      noAccount: "Don't have an account?",
      register: "Register",
      emailRequired: "Enter your email.",
      passwordRequired: "Enter your password.",
      loginError: "Unable to sign in.",
      checking: "Checking authentication...",
    },

    recovery: {
      brandTitle: "Secure account recovery",
      brandDescription:
        "Get a one-time link and set a new password for your AI-Su account.",
      forgotTitle: "Reset your password",
      forgotDescription: "Enter the email address used for registration.",
      emailRequired: "Enter your email.",
      send: "Get reset link",
      sending: "Sending...",
      sent:
        "If an account with this email exists, password reset instructions have been sent.",
      openDevelopmentLink: "Open local reset link",
      developmentNote:
        "Local development mode: in a deployed environment this link is sent by email.",
      requestError: "Unable to request a password reset.",
      backToLogin: "Back to sign in",
      resetTitle: "Set a new password",
      resetDescription: "Choose a new password containing at least 12 characters.",
      newPassword: "New password",
      confirmPassword: "Confirm password",
      passwordPlaceholder: "At least 12 characters",
      confirmPlaceholder: "Enter the password again",
      invalidLink: "The password reset link is invalid.",
      passwordLength: "The password must contain at least 12 characters.",
      passwordMismatch: "The passwords do not match.",
      save: "Save new password",
      saving: "Saving...",
      resetError: "Unable to reset the password.",
      resetSuccess: "Your password has been reset. You can now sign in.",
      signIn: "Continue to sign in",
    },

    register: {
      eyebrow: "ACCOUNT CREATION",
      title: "Create an account",
      description:
        "Access the Energy Data Lake, AI agents, analytics, and the future automation platform.",
      formTitle: "Register",
      formDescription:
        "Create your AI-Su account.",
      fullName: "Full name",
      fullNamePlaceholder: "User name",
      email: "Email",
      password: "Password",
      passwordPlaceholder: "At least 8 characters",
      submit: "Create account",
      submitting: "Creating...",
      haveAccount: "Already have an account?",
      login: "Sign in",
      required: "Enter email and password.",
      error: "Registration failed.",
    },
  },

  profile: {
    eyebrow: "ACCOUNT",
    title: "User Profile",
    description:
      "Manage personal information, integrations, and access to AI-Su.",

    editProfile: "Edit profile",
    email: "Email",
    organization: "Organization",
    role: "Role",
    position: "Position",
    phone: "Phone",
    userId: "User ID",
    fullName: "Full name",
    loading: "Loading profile...",
    defaultUser: "AI-Su User",

    saveSuccess: "Profile saved successfully.",
    loadError: "Failed to load profile data.",
    saveError: "Failed to save profile.",

    credentials: {
      loading: "Loading API keys…",
      loadError: "Could not load API keys.",
      retry: "Try again",

      title: "API keys",
      description:
        "Encrypted personal API credential for Anthropic Claude.",
      empty: "No API keys configured.",
      add: "Add API key",
      provider: "Provider",
      name: "Credential name",
      namePlaceholder: "Claude Production",
      secret: "API key",
      secretPlaceholder: "sk-...",
      save: "Save key",
      encrypting: "Encrypting...",
      saved: "API key encrypted and saved.",
      deleted: "API key deleted.",
      deleteConfirm: "Delete this API key?",
      required:
        "Provider, credential name, and API key are required.",
      saveError: "Could not save the API key.",
      deleteError: "Could not delete the API key.",
    },
    security: {
      title: "Security",
      description: "Change your account password.",
      change: "Change password",
      current: "Current password",
      currentPlaceholder: "Enter current password",
      next: "New password",
      nextPlaceholder: "At least 12 characters",
      confirm: "Confirm new password",
      confirmPlaceholder: "Enter the new password again",
      save: "Save password",
      tooShort: "The new password must contain at least 12 characters.",
      mismatch: "The new password and confirmation do not match.",
      same: "The new password must differ from the current password.",
      changed: "Password changed successfully.",
      changeError: "Unable to change the password.",
    },
  },

  settings: {
    eyebrow: "PLATFORM",
    title: "Settings",
    description:
      "Interface, security, notification, and integration settings.",
    saveChanges: "Save changes",
    saved: "Settings saved successfully.",
    loadError: "Failed to load settings.",
    saveError: "Failed to save settings.",

    appearance: {
      title: "Appearance",
      description: "Configure the platform appearance.",
      theme: "Theme",
      themeDescription: "Light / Dark interface",
    },

    notifications: {
      title: "Notifications",
      description: "Manage system notifications.",
      critical: "Critical alerts",
      criticalDescription:
        "Emergency and pre-emergency events",
      agents: "AI agent events",
      agentsDescription:
        "Completed analyses and new recommendations",
    },

    security: {
      title: "Security",
      description: "Account security settings.",
      password: "Password",
      passwordDescription: "Change user password",
      changePassword: "Change password",
      sessions: "Active sessions",
      sessionsDescription: "JWT session management",
      currentPlaceholder: "Current password",
      newPlaceholder: "New password (at least 12 characters)",
      changed: "Password changed",
      changeError: "Unable to change the password",
    },

    integrations: {
      title: "Integrations",
      description: "External platforms and services.",
      aiProviders: "AI providers",
      aiProvidersDescription:
        "Anthropic Claude",
      credentialsProfile: "Credentials in profile",
      agentModelTitle: "AI agent model",
      agentModelDescription: "Provider, project or personal credential, and an available model",
      projectCredential: "Project credential (.env)",
      getModels: "Get models",
      modelId: "Model ID",
      llmReady: "LLM: connected",
      llmAuthError: "LLM provider authentication failed. Check the API key in settings.",
      modelUnavailable: "The credential is valid, but the selected model is unavailable. Get the model list and select an available model.",
      credentialSource: "credential source",
      personal: "personal",
      project: "project .env",
      modelsError: "Unable to retrieve models",
    },

    platform: {
      title: "Platform",
      description: "AI-Su system settings.",
      language: "Language",
      languageDescription:
        "Platform interface language",
      environment: "Environment",
      environmentDescription:
        "Current application environment",
    },

    advanced: {
      title: "Advanced",
      description: "Advanced platform settings.",
      backend: "API backend",
      backendDescription: "AI-Su REST API",
      storage: "Account settings storage",
      storageDescription:
        "PostgreSQL persistent storage",
    },
  },

  placeholders: {
    dataLakeTitle: "Energy Data Lake",
    dataLakeDescription:
      "Data sources, datasets, documents, and the Knowledge Graph.",
    analyticsTitle: "Energy Analytics",
    analyticsDescription:
      "Forecasting, analysis, and anomaly detection.",
    automationTitle: "Automation",
    automationDescription:
      "AI workflow and automation builder.",
  },
};

export default en;
