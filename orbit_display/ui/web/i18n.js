// Lightweight i18n: English strings live next to the code as fallbacks; other
// languages override by key. Missing keys fall back to English automatically.
// Contributions welcome — see docs/TRANSLATING.md.

export const LANGS = {
  en: "English", es: "Español", de: "Deutsch", fr: "Français", pt: "Português", ru: "Русский", tr: "Türkçe",
  zh: "简体中文", ja: "日本語", ko: "한국어", hi: "हिन्दी", bn: "বাংলা", ar: "العربية",
};
const RTL = new Set(["ar"]);

const T = {
  es: {
    accel3d: "Aceleración 3D", reduceAnim: "Reducir animaciones", advanced: "Configuración avanzada", personalize: "Personalizar", security: "Permisos", adminTitle: "Acceso de administrador", restartToApply: "Reinicia Orbit para aplicar este cambio.", 
    performance: "Rendimiento", tier_auto: "Automático", tier_high: "Alto", tier_balanced: "Equilibrado", tier_low: "Bajo", animations: "Animaciones", anim_system: "Según el sistema", anim_on: "Activadas", anim_off: "Desactivadas", fpsLimit: "Límite de FPS", fps_display: "Según pantalla", hwAccel: "Aceleración por hardware", useGpu: "Usar la tarjeta gráfica (GPU)", restartNow: "Reiniciar ahora", restartNeeded: "Reinicio necesario", runningNow: "Funcionando ahora", 
    heroLabel: "Brillo de la pantalla", snapshot: "Resumen de pantalla", recommendations: "Recomendaciones", pictureColor: "Imagen y color",
    gamingMotion: "Juegos y movimiento", profilesAuto: "Perfiles y automatización", keepChanges: "¿Mantener estos cambios?", revertingSoon: "Orbit revierte automáticamente al terminar el tiempo.",
    revert: "Revertir", keep: "Mantener", controls: "controles", looks: "estilos", overdrive: "Overdrive", adaptiveSync: "Adaptive-Sync", on: "Activado", off: "Desactivado",
    softwareColor: "Color por software", builtIn: "Integrada", switchDisplay: "Cambiar pantalla", demoMode: "Modo demo", noDisplay: "Sin pantalla", syncAll: "Sincronizar brillo en todas",
    redetect: "Volver a detectar", synced: "Brillo sincronizado", redetected: "Pantallas detectadas de nuevo", viaDdc: "DDC/CI", viaSoftware: "Atenuación por software", viaBacklight: "Retroiluminación integrada",
    unavailable: "No disponible", snapRunning: "{name} funciona a {w}×{h} y {hz} Hz por {conn}.", pipelineHealthy: "Canal de color en buen estado", pipelineIssues: "El canal de color necesita atención",
    offline: "El servicio local de Orbit no responde.", kept: "Cambios mantenidos", reverted: "Revertido", picture: "Imagen", color: "Color", more: "Más", softColor: "Color por software", comfort: "Confort visual",
    gpuColor: "Color de GPU", health: "Salud del canal de color", gaming: "Juegos", motionLab: "Laboratorio de movimiento", displayMode: "Resolución y frecuencia", crosshair: "Mira",
    inputAudio: "Entrada, audio y KVM", osdPower: "OSD y energía", automation: "Automatización", schedule: "Horario día y noche", appRules: "Perfiles por aplicación", hotkeys: "Atajos y recuperación",
    integrations: "Integraciones", apply: "Aplicar", applied: "Aplicado", save: "Guardar", saved: "Guardado", import: "Importar", export: "Exportar", delete: "Eliminar", settings: "Ajustes", language: "Idioma",
    accent: "Color de acento", about: "Acerca de y atajos", logs: "Diagnóstico", vendors: "Paquetes de fabricante", vcpLab: "Laboratorio de registros", tools: "Herramientas", displays: "pantallas",
    ctl_brightness: "Brillo", ctl_contrast: "Contraste", ctl_sharpness: "Nitidez", ctl_overdrive: "Overdrive", ctl_low_blue_light: "Luz azul reducida", ctl_input: "Entrada", ctl_volume: "Volumen",
    lvl_Off: "No", lvl_On: "Sí", lvl_Normal: "Normal", lvl_Low: "Bajo", lvl_Medium: "Medio", lvl_High: "Alto", lvl_Max: "Máx.", saveCurrent: "Guardar estilo actual", thisDisplay: "Esta pantalla", allDisplays: "Todas las pantallas",
  },
  de: {
    accel3d: "3D-Beschleunigung", reduceAnim: "Animationen reduzieren", advanced: "Erweiterte Einstellungen", personalize: "Personalisieren", security: "Berechtigungen", adminTitle: "Administratorzugriff", restartToApply: "Starte Orbit neu, um die Änderung zu übernehmen.", 
    performance: "Leistung", tier_auto: "Automatisch", tier_high: "Hoch", tier_balanced: "Ausgewogen", tier_low: "Niedrig", animations: "Animationen", anim_system: "Wie System", anim_on: "An", anim_off: "Aus", fpsLimit: "FPS-Limit", fps_display: "Wie Display", hwAccel: "Hardwarebeschleunigung", useGpu: "Grafikkarte (GPU) verwenden", restartNow: "Jetzt neu starten", restartNeeded: "Neustart erforderlich", runningNow: "Aktuell", 
    heroLabel: "Bildschirm­helligkeit", snapshot: "Display-Übersicht", recommendations: "Empfehlungen", pictureColor: "Bild & Farbe", gamingMotion: "Gaming & Bewegung", profilesAuto: "Profile & Automatik",
    keepChanges: "Diese Änderungen behalten?", revertingSoon: "Orbit setzt automatisch zurück, wenn der Timer abläuft.", revert: "Zurücksetzen", keep: "Behalten", controls: "Regler", looks: "Looks",
    on: "An", off: "Aus", softwareColor: "Software-Farbe", builtIn: "Integriert", switchDisplay: "Display wechseln", demoMode: "Demomodus", noDisplay: "Kein Display", syncAll: "Helligkeit überall angleichen",
    redetect: "Neu erkennen", synced: "Helligkeit angeglichen", redetected: "Displays neu erkannt", viaSoftware: "Software-Dimmung", viaBacklight: "Integrierte Hintergrundbeleuchtung", unavailable: "Nicht verfügbar",
    snapRunning: "{name} läuft mit {w}×{h} bei {hz} Hz über {conn}.", pipelineHealthy: "Farbpipeline in Ordnung", pipelineIssues: "Farbpipeline braucht Aufmerksamkeit", offline: "Der lokale Orbit-Dienst ist nicht erreichbar.",
    kept: "Änderungen behalten", reverted: "Zurückgesetzt", picture: "Bild", color: "Farbe", more: "Mehr", softColor: "Software-Farbe", comfort: "Augenkomfort", gpuColor: "GPU-Farbe", health: "Farbpipeline-Check",
    gaming: "Gaming", motionLab: "Bewegungslabor", displayMode: "Auflösung & Bildrate", crosshair: "Fadenkreuz", inputAudio: "Eingang, Audio & KVM", osdPower: "OSD & Energie", automation: "Automatik",
    schedule: "Tag- & Nachtplan", appRules: "Profile pro App", hotkeys: "Tastenkürzel & Wiederherstellung", integrations: "Integrationen", apply: "Anwenden", applied: "Angewendet", save: "Speichern", saved: "Gespeichert",
    import: "Importieren", export: "Exportieren", delete: "Löschen", settings: "Einstellungen", language: "Sprache", accent: "Akzentfarbe", about: "Info & Tastenkürzel", logs: "Diagnose", vendors: "Hersteller-Pakete",
    vcpLab: "Registerlabor", tools: "Werkzeuge", displays: "Displays", ctl_brightness: "Helligkeit", ctl_contrast: "Kontrast", ctl_sharpness: "Schärfe", ctl_low_blue_light: "Blaulichtfilter", ctl_input: "Eingang",
    ctl_volume: "Lautstärke", lvl_Off: "Aus", lvl_On: "An", lvl_Low: "Niedrig", lvl_Medium: "Mittel", lvl_High: "Hoch", lvl_Max: "Max", saveCurrent: "Aktuellen Look speichern", thisDisplay: "Dieses Display", allDisplays: "Alle Displays",
  },
  fr: {
    accel3d: "Accélération 3D", reduceAnim: "Réduire les animations", advanced: "Paramètres avancés", personalize: "Personnaliser", security: "Autorisations", adminTitle: "Accès administrateur", restartToApply: "Redémarrez Orbit pour appliquer ce changement.", 
    performance: "Performances", tier_auto: "Auto", tier_high: "Élevé", tier_balanced: "Équilibré", tier_low: "Faible", animations: "Animations", anim_system: "Comme le système", anim_on: "Activées", anim_off: "Désactivées", fpsLimit: "Limite d’images/s", fps_display: "Comme l’écran", hwAccel: "Accélération matérielle", useGpu: "Utiliser la carte graphique (GPU)", restartNow: "Redémarrer", restartNeeded: "Redémarrage requis", runningNow: "En ce moment", 
    heroLabel: "Luminosité de l’écran", snapshot: "Aperçu de l’écran", recommendations: "Recommandations", pictureColor: "Image et couleur", gamingMotion: "Jeu et mouvement", profilesAuto: "Profils et automatisation",
    keepChanges: "Conserver ces changements ?", revertingSoon: "Orbit annule automatiquement à la fin du minuteur.", revert: "Annuler", keep: "Conserver", controls: "réglages", looks: "styles", on: "Activé", off: "Désactivé",
    softwareColor: "Couleur logicielle", builtIn: "Intégré", switchDisplay: "Changer d’écran", demoMode: "Mode démo", noDisplay: "Aucun écran", syncAll: "Synchroniser la luminosité", redetect: "Redétecter",
    synced: "Luminosité synchronisée", redetected: "Écrans redétectés", viaSoftware: "Atténuation logicielle", viaBacklight: "Rétroéclairage intégré", unavailable: "Indisponible",
    snapRunning: "{name} fonctionne en {w}×{h} à {hz} Hz via {conn}.", pipelineHealthy: "Chaîne couleur saine", pipelineIssues: "La chaîne couleur demande de l’attention", offline: "Le service local d’Orbit ne répond pas.",
    kept: "Changements conservés", reverted: "Annulé", picture: "Image", color: "Couleur", more: "Plus", softColor: "Couleur logicielle", comfort: "Confort visuel", gpuColor: "Couleur GPU", health: "Santé de la chaîne couleur",
    gaming: "Jeu", motionLab: "Labo de mouvement", displayMode: "Résolution et fréquence", crosshair: "Viseur", inputAudio: "Entrée, audio et KVM", osdPower: "OSD et alimentation", automation: "Automatisation",
    schedule: "Programme jour et nuit", appRules: "Profils par application", hotkeys: "Raccourcis et récupération", integrations: "Intégrations", apply: "Appliquer", applied: "Appliqué", save: "Enregistrer", saved: "Enregistré",
    import: "Importer", export: "Exporter", delete: "Supprimer", settings: "Paramètres", language: "Langue", accent: "Couleur d’accent", about: "À propos et raccourcis", logs: "Diagnostic", vendors: "Packs constructeur",
    vcpLab: "Labo des registres", tools: "Outils", displays: "écrans", ctl_brightness: "Luminosité", ctl_contrast: "Contraste", ctl_sharpness: "Netteté", ctl_low_blue_light: "Lumière bleue réduite", ctl_input: "Entrée",
    ctl_volume: "Volume", lvl_Off: "Non", lvl_On: "Oui", lvl_Low: "Faible", lvl_Medium: "Moyen", lvl_High: "Élevé", lvl_Max: "Max", saveCurrent: "Enregistrer le style actuel", thisDisplay: "Cet écran", allDisplays: "Tous les écrans",
  },
  pt: {
    heroLabel: "Brilho da tela", snapshot: "Resumo da tela", recommendations: "Recomendações", pictureColor: "Imagem e cor", gamingMotion: "Jogos e movimento", profilesAuto: "Perfis e automação",
    keepChanges: "Manter estas alterações?", revertingSoon: "O Orbit reverte automaticamente quando o tempo acabar.", revert: "Reverter", keep: "Manter", controls: "controles", looks: "visuais", on: "Ligado", off: "Desligado",
    softwareColor: "Cor por software", builtIn: "Integrada", switchDisplay: "Trocar tela", demoMode: "Modo demo", noDisplay: "Nenhuma tela", syncAll: "Sincronizar brilho em todas", redetect: "Detectar novamente",
    synced: "Brilho sincronizado", redetected: "Telas detectadas novamente", unavailable: "Indisponível", snapRunning: "{name} está em {w}×{h} a {hz} Hz via {conn}.", pipelineHealthy: "Pipeline de cor saudável",
    offline: "O serviço local do Orbit não responde.", picture: "Imagem", color: "Cor", more: "Mais", comfort: "Conforto visual", gaming: "Jogos", crosshair: "Mira", automation: "Automação", apply: "Aplicar",
    applied: "Aplicado", save: "Salvar", saved: "Salvo", import: "Importar", export: "Exportar", delete: "Excluir", settings: "Configurações", language: "Idioma", tools: "Ferramentas", displays: "telas",
    ctl_brightness: "Brilho", ctl_contrast: "Contraste", ctl_sharpness: "Nitidez", ctl_low_blue_light: "Luz azul reduzida", ctl_input: "Entrada", ctl_volume: "Volume", lvl_Off: "Não", lvl_On: "Sim", lvl_Low: "Baixo", lvl_Medium: "Médio", lvl_High: "Alto",
  },
  ru: {
    heroLabel: "Яркость экрана", snapshot: "Сводка дисплея", recommendations: "Рекомендации", pictureColor: "Изображение и цвет", gamingMotion: "Игры и движение", profilesAuto: "Профили и автоматизация",
    keepChanges: "Сохранить изменения?", revertingSoon: "Orbit отменит их автоматически по таймеру.", revert: "Отменить", keep: "Сохранить", controls: "настроек", looks: "профилей", on: "Вкл", off: "Выкл",
    softwareColor: "Программный цвет", builtIn: "Встроенный", switchDisplay: "Сменить дисплей", demoMode: "Демо-режим", noDisplay: "Нет дисплея", syncAll: "Синхронизировать яркость", redetect: "Обнаружить заново",
    unavailable: "Недоступно", snapRunning: "{name}: {w}×{h}, {hz} Гц, подключение {conn}.", offline: "Локальная служба Orbit недоступна.", picture: "Изображение", color: "Цвет", more: "Ещё", comfort: "Комфорт для глаз",
    gaming: "Игры", crosshair: "Прицел", automation: "Автоматизация", apply: "Применить", applied: "Применено", save: "Сохранить", saved: "Сохранено", import: "Импорт", export: "Экспорт", delete: "Удалить",
    settings: "Настройки", language: "Язык", tools: "Инструменты", displays: "дисплеев", ctl_brightness: "Яркость", ctl_contrast: "Контраст", ctl_sharpness: "Резкость", ctl_low_blue_light: "Фильтр синего", ctl_input: "Вход", ctl_volume: "Громкость",
  },
  tr: {
    heroLabel: "Ekran Parlaklığı", snapshot: "Ekran Özeti", recommendations: "Öneriler", pictureColor: "Görüntü ve Renk", gamingMotion: "Oyun ve Hareket", profilesAuto: "Profiller ve Otomasyon",
    keepChanges: "Bu değişiklikler kalsın mı?", revert: "Geri al", keep: "Koru", on: "Açık", off: "Kapalı", demoMode: "Demo modu", syncAll: "Parlaklığı eşitle", redetect: "Yeniden algıla",
    snapRunning: "{name}, {conn} üzerinden {w}×{h} {hz} Hz çalışıyor.", picture: "Görüntü", color: "Renk", more: "Daha fazla", gaming: "Oyun", apply: "Uygula", save: "Kaydet", settings: "Ayarlar", language: "Dil",
    ctl_brightness: "Parlaklık", ctl_contrast: "Kontrast", ctl_low_blue_light: "Mavi ışık filtresi",
  },
  zh: {
    accel3d: "3D 加速", reduceAnim: "减少动画", advanced: "高级设置", personalize: "个性化", security: "权限", adminTitle: "管理员权限", restartToApply: "重启 Orbit 以应用此更改。", 
    performance: "性能", tier_auto: "自动", tier_high: "高", tier_balanced: "均衡", tier_low: "低", animations: "动画", anim_system: "跟随系统", anim_on: "开", anim_off: "关", fpsLimit: "帧率上限", fps_display: "跟随显示器", hwAccel: "硬件加速", useGpu: "使用显卡 (GPU)", restartNow: "立即重启", restartNeeded: "需要重启", runningNow: "当前运行", 
    heroLabel: "显示器亮度", snapshot: "显示器概览", recommendations: "建议", pictureColor: "画面与色彩", gamingMotion: "游戏与动态", profilesAuto: "配置与自动化",
    keepChanges: "保留这些显示更改？", revertingSoon: "计时结束后 Orbit 会自动还原。", revert: "还原", keep: "保留", controls: "项控制", looks: "个配置", on: "开", off: "关",
    softwareColor: "软件色彩", builtIn: "内置屏幕", switchDisplay: "切换显示器", demoMode: "演示模式", noDisplay: "未检测到显示器", syncAll: "同步所有显示器亮度", redetect: "重新检测",
    synced: "亮度已同步", redetected: "已重新检测显示器", viaSoftware: "软件调光", viaBacklight: "内置背光", unavailable: "不可用", snapRunning: "{name} 正以 {w}×{h} {hz} Hz 通过 {conn} 运行。",
    pipelineHealthy: "色彩管线正常", pipelineIssues: "色彩管线需要注意", offline: "无法连接 Orbit 本地服务。", kept: "已保留更改", reverted: "已还原", picture: "画面", color: "色彩", more: "更多",
    softColor: "软件色彩", comfort: "护眼", gpuColor: "GPU 色彩", health: "色彩管线检查", gaming: "游戏", motionLab: "动态测试", displayMode: "分辨率与刷新率", crosshair: "准星",
    inputAudio: "输入、音频与 KVM", osdPower: "OSD 与电源", automation: "自动化", schedule: "昼夜计划", appRules: "按应用切换配置", hotkeys: "快捷键与恢复", integrations: "集成",
    apply: "应用", applied: "已应用", save: "保存", saved: "已保存", import: "导入", export: "导出", delete: "删除", settings: "设置", language: "语言", accent: "强调色", about: "关于与快捷键",
    logs: "诊断", vendors: "厂商包", vcpLab: "寄存器实验室", tools: "工具", displays: "台显示器", ctl_brightness: "亮度", ctl_contrast: "对比度", ctl_sharpness: "锐度", ctl_overdrive: "过驱动",
    ctl_low_blue_light: "低蓝光", ctl_input: "输入源", ctl_volume: "音量", lvl_Off: "关", lvl_On: "开", lvl_Normal: "标准", lvl_Low: "低", lvl_Medium: "中", lvl_High: "高", lvl_Max: "最大",
    saveCurrent: "保存当前配置", thisDisplay: "此显示器", allDisplays: "所有显示器",
  },
  ja: {
    heroLabel: "ディスプレイの明るさ", snapshot: "ディスプレイ概要", recommendations: "おすすめ", pictureColor: "画質と色", gamingMotion: "ゲームと動き", profilesAuto: "プロファイルと自動化",
    keepChanges: "この変更を保持しますか？", revertingSoon: "時間切れになると自動的に元に戻ります。", revert: "元に戻す", keep: "保持", on: "オン", off: "オフ", softwareColor: "ソフトウェアカラー",
    builtIn: "内蔵", demoMode: "デモモード", syncAll: "全画面の明るさを同期", redetect: "再検出", snapRunning: "{name} は {conn} 経由で {w}×{h}・{hz} Hz で動作中です。", offline: "Orbit のローカルサービスに接続できません。",
    picture: "画質", color: "色", more: "その他", comfort: "目の保護", gaming: "ゲーム", crosshair: "クロスヘア", automation: "自動化", apply: "適用", save: "保存", import: "読み込み", export: "書き出し",
    delete: "削除", settings: "設定", language: "言語", tools: "ツール", ctl_brightness: "明るさ", ctl_contrast: "コントラスト", ctl_sharpness: "シャープネス", ctl_low_blue_light: "ブルーライト軽減", ctl_input: "入力", ctl_volume: "音量",
  },
  ko: {
    heroLabel: "디스플레이 밝기", snapshot: "디스플레이 요약", recommendations: "추천", pictureColor: "화면 및 색상", gamingMotion: "게임 및 모션", profilesAuto: "프로필 및 자동화",
    keepChanges: "변경 사항을 유지할까요?", revert: "되돌리기", keep: "유지", on: "켜짐", off: "꺼짐", demoMode: "데모 모드", syncAll: "모든 화면 밝기 동기화", redetect: "다시 감지",
    snapRunning: "{name}이(가) {conn}로 {w}×{h} {hz}Hz에서 실행 중입니다.", picture: "화면", color: "색상", more: "더 보기", gaming: "게임", apply: "적용", save: "저장", settings: "설정", language: "언어",
    ctl_brightness: "밝기", ctl_contrast: "명암", ctl_low_blue_light: "블루라이트 감소",
  },
  hi: {
    accel3d: "3D एक्सेलेरेशन", reduceAnim: "एनिमेशन कम करें", advanced: "एडवांस्ड सेटिंग्स", personalize: "पर्सनलाइज़", security: "अनुमतियाँ", adminTitle: "एडमिनिस्ट्रेटर एक्सेस", 
    performance: "परफ़ॉर्मेंस", tier_auto: "ऑटो", tier_high: "हाई", tier_balanced: "बैलेंस्ड", tier_low: "लो", animations: "एनिमेशन", anim_system: "सिस्टम के अनुसार", anim_on: "चालू", anim_off: "बंद", hwAccel: "हार्डवेयर एक्सेलेरेशन", useGpu: "ग्राफ़िक्स कार्ड (GPU) इस्तेमाल करें", restartNow: "अभी रीस्टार्ट करें", 
    heroLabel: "डिस्प्ले ब्राइटनेस", snapshot: "डिस्प्ले सारांश", recommendations: "सुझाव", pictureColor: "पिक्चर और रंग", gamingMotion: "गेमिंग और मोशन", profilesAuto: "प्रोफ़ाइल और ऑटोमेशन",
    keepChanges: "क्या ये बदलाव रखें?", revertingSoon: "टाइमर खत्म होने पर Orbit अपने-आप पहले जैसा कर देगा।", revert: "वापस करें", keep: "रखें", on: "चालू", off: "बंद", softwareColor: "सॉफ़्टवेयर रंग",
    builtIn: "बिल्ट-इन", demoMode: "डेमो मोड", syncAll: "सभी स्क्रीन की ब्राइटनेस एक करें", redetect: "फिर से खोजें", snapRunning: "{name} {conn} पर {w}×{h}, {hz} Hz पर चल रहा है।",
    offline: "Orbit की लोकल सेवा उपलब्ध नहीं है।", picture: "पिक्चर", color: "रंग", more: "और", comfort: "आँखों का आराम", gaming: "गेमिंग", automation: "ऑटोमेशन", apply: "लागू करें", save: "सहेजें",
    settings: "सेटिंग्स", language: "भाषा", tools: "टूल्स", ctl_brightness: "ब्राइटनेस", ctl_contrast: "कॉन्ट्रास्ट", ctl_low_blue_light: "लो ब्लू लाइट", ctl_input: "इनपुट", ctl_volume: "वॉल्यूम",
  },
  bn: {
    accel3d: "3D অ্যাক্সেলারেশন", accel3dDesc: "গ্লোয়িং 3D ইফেক্টের জন্য গ্রাফিক্স কার্ড ব্যবহার করে। পুরোনো পিসিতে বা উইন্ডো ঝিলমিল করলে বন্ধ করুন।", reduceAnim: "অ্যানিমেশন কমান", reduceAnimDesc: "চলমান ইফেক্ট বন্ধ করে স্থির ব্যাকগ্রাউন্ড দেখায়। চোখ ও ব্যাটারির জন্য আরামদায়ক।", advanced: "অ্যাডভান্সড সেটিংস", advancedSub: "পারফরম্যান্স মোড, ফ্রেম রেট, লাইভ তথ্য, ডায়াগনস্টিক", personalize: "নিজের মতো সাজান", appearance: "ডিসপ্লে ও মোশন", security: "অনুমতি", adminTitle: "অ্যাডমিনিস্ট্রেটর অ্যাক্সেস", adminOn: "অ্যাডমিনিস্ট্রেটর হিসেবে চলছে — হার্ডওয়্যারের পূর্ণ নিয়ন্ত্রণ আছে।", restartToApply: "পরিবর্তনটি চালু করতে Orbit রিস্টার্ট করুন।", settingsLead: "Orbit-কে নিজের মতো করে নিন। এখানের সব সেটিং নিরাপদে বদলানো যায়।", resetDefaults: "ডিফল্টে ফেরান", yes: "হ্যাঁ", no: "না", 
    performance: "পারফরম্যান্স", tier_auto: "অটো", tier_high: "হাই", tier_balanced: "ব্যালান্সড", tier_low: "লো", animations: "অ্যানিমেশন", anim_system: "সিস্টেম অনুযায়ী", anim_on: "চালু", anim_off: "বন্ধ", fpsLimit: "ফ্রেম রেট সীমা", fps_display: "ডিসপ্লে অনুযায়ী", hwAccel: "হার্ডওয়্যার অ্যাক্সেলারেশন", useGpu: "গ্রাফিক্স কার্ড (GPU) ব্যবহার করুন", restartNow: "এখনই রিস্টার্ট করুন", restartNeeded: "রিস্টার্ট দরকার", runningNow: "এখন চলছে", perfDown: "এই পিসিতে মসৃণ রাখতে {tier} মোডে বদলানো হয়েছে।", 
    heroLabel: "ডিসপ্লে উজ্জ্বলতা", snapshot: "ডিসপ্লে সারসংক্ষেপ", recommendations: "পরামর্শ", pictureColor: "ছবি ও রং", gamingMotion: "গেমিং ও মোশন", profilesAuto: "প্রোফাইল ও অটোমেশন",
    keepChanges: "এই পরিবর্তনগুলো রাখবেন?", revertingSoon: "টাইমার শেষ হলে Orbit নিজে থেকেই আগের অবস্থায় ফিরিয়ে দেবে।", revert: "ফিরিয়ে নিন", keep: "রাখুন", controls: "নিয়ন্ত্রণ", looks: "প্রোফাইল",
    on: "চালু", off: "বন্ধ", softwareColor: "সফটওয়্যার রং", builtIn: "বিল্ট-ইন", switchDisplay: "ডিসপ্লে বদলান", demoMode: "ডেমো মোড", noDisplay: "কোনো ডিসপ্লে নেই", syncAll: "সব স্ক্রিনের উজ্জ্বলতা মেলান",
    redetect: "আবার খুঁজুন", synced: "উজ্জ্বলতা মেলানো হয়েছে", redetected: "ডিসপ্লে আবার খোঁজা হয়েছে", viaSoftware: "সফটওয়্যার ডিমিং", viaBacklight: "বিল্ট-ইন ব্যাকলাইট", unavailable: "উপলভ্য নয়",
    snapRunning: "{name} {conn} দিয়ে {w}×{h}, {hz} Hz-এ চলছে।", pipelineHealthy: "রঙের পাইপলাইন ঠিক আছে", pipelineIssues: "রঙের পাইপলাইনে মনোযোগ দরকার", offline: "Orbit-এর লোকাল সার্ভিসে সংযোগ করা যাচ্ছে না।",
    kept: "পরিবর্তন রাখা হয়েছে", reverted: "ফিরিয়ে নেওয়া হয়েছে", picture: "ছবি", color: "রং", more: "আরও", softColor: "সফটওয়্যার রং", comfort: "চোখের আরাম", gpuColor: "GPU রং", health: "রঙের পাইপলাইন যাচাই",
    gaming: "গেমিং", motionLab: "মোশন ল্যাব", displayMode: "রেজোলিউশন ও রিফ্রেশ", crosshair: "ক্রসহেয়ার", inputAudio: "ইনপুট, অডিও ও KVM", osdPower: "OSD ও পাওয়ার", automation: "অটোমেশন",
    schedule: "দিন ও রাতের সময়সূচি", appRules: "অ্যাপ অনুযায়ী প্রোফাইল", hotkeys: "হটকি ও পুনরুদ্ধার", integrations: "ইন্টিগ্রেশন", apply: "প্রয়োগ করুন", applied: "প্রয়োগ হয়েছে", save: "সংরক্ষণ",
    saved: "সংরক্ষিত", import: "ইমপোর্ট", export: "এক্সপোর্ট", delete: "মুছুন", settings: "সেটিংস", language: "ভাষা", accent: "অ্যাকসেন্ট রং", about: "পরিচিতি ও শর্টকাট", logs: "ডায়াগনস্টিক",
    vendors: "ভেন্ডর প্যাক", vcpLab: "রেজিস্টার ল্যাব", tools: "টুলস", displays: "টি ডিসপ্লে", ctl_brightness: "উজ্জ্বলতা", ctl_contrast: "কনট্রাস্ট", ctl_sharpness: "শার্পনেস", ctl_overdrive: "ওভারড্রাইভ",
    ctl_low_blue_light: "নীল আলো কমানো", ctl_input: "ইনপুট", ctl_volume: "ভলিউম", lvl_Off: "বন্ধ", lvl_On: "চালু", lvl_Normal: "সাধারণ", lvl_Low: "কম", lvl_Medium: "মাঝারি", lvl_High: "বেশি", lvl_Max: "সর্বোচ্চ",
    saveCurrent: "বর্তমান লুক সংরক্ষণ", thisDisplay: "এই ডিসপ্লে", allDisplays: "সব ডিসপ্লে",
  },
  ar: {
    heroLabel: "سطوع الشاشة", snapshot: "ملخص الشاشة", recommendations: "توصيات", pictureColor: "الصورة والألوان", gamingMotion: "الألعاب والحركة", profilesAuto: "الملفات الشخصية والأتمتة",
    keepChanges: "هل تريد الإبقاء على هذه التغييرات؟", revertingSoon: "سيعيد Orbit الإعدادات تلقائيًا عند انتهاء المؤقت.", revert: "تراجع", keep: "إبقاء", on: "تشغيل", off: "إيقاف",
    softwareColor: "ألوان برمجية", builtIn: "مدمجة", demoMode: "وضع العرض", syncAll: "مزامنة السطوع لكل الشاشات", redetect: "إعادة الاكتشاف", snapRunning: "تعمل {name} بدقة {w}×{h} وتردد {hz} هرتز عبر {conn}.",
    offline: "خدمة Orbit المحلية غير متاحة.", picture: "الصورة", color: "اللون", more: "المزيد", comfort: "راحة العين", gaming: "الألعاب", automation: "الأتمتة", apply: "تطبيق", save: "حفظ",
    settings: "الإعدادات", language: "اللغة", tools: "الأدوات", ctl_brightness: "السطوع", ctl_contrast: "التباين", ctl_low_blue_light: "تقليل الضوء الأزرق", ctl_input: "الإدخال", ctl_volume: "مستوى الصوت",
  },
};

let lang = "en";

export function setLang(code) {
  const base = String(code || "en").toLowerCase().split("-")[0];
  lang = LANGS[base] ? base : "en";
  document.documentElement.lang = lang;
  document.documentElement.dir = RTL.has(lang) ? "rtl" : "ltr";
}

export function currentLang() {
  return lang;
}

export function t(key, fallback) {
  return (T[lang] && T[lang][key]) || fallback || key;
}

export function applyStaticStrings() {
  for (const el of document.querySelectorAll("[data-i18n]")) {
    el.dataset.i18nEn ??= el.textContent;
    el.textContent = t(el.dataset.i18n, el.dataset.i18nEn);
  }
  for (const el of document.querySelectorAll("[data-i18n-aria]")) {
    el.dataset.i18nAriaEn ??= el.getAttribute("aria-label");
    el.setAttribute("aria-label", t(el.dataset.i18nAria, el.dataset.i18nAriaEn));
  }
}
