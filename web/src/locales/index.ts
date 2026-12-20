export type Lang = "zh" | "en";

export interface Strings {
  appTitle: string;
  cases: string;
  settings: string;
  importAudio: string;
  chooseFile: string;
  modeInvestigation: string;
  modeReview: string;
  importAction: string;
  emptyCases: string;
  statusImported: string;
  statusAnalyzing: string;
  statusReady: string;
  statusReviewing: string;
  statusComplete: string;
  startAnalysis: string;
  analysisRunning: string;
  analysisFailed: string;
  stageLabels: Record<string, string>;
  verdict: string;
  legs: string;
  alternatives: string;
  disclaimer: string;
  reviewOffer: string;
  startReview: string;
  ignoreOffer: string;
  tasks: string;
  resume: string;
  skip: string;
  prepared: string;
  stepPrepare: string;
  stepMaterial: string;
  stepConfirm: string;
  copyLocation: string;
  copyInterval: string;
  copied: string;
  attachMaterial: string;
  attachedCount: string;
  confirmPending: string;
  backToCase: string;
  providerTitle: string;
  baseUrl: string;
  modelId: string;
  apiKey: string;
  save: string;
  saved: string;
  keyNeverStored: string;
  staleRefresh: string;
  loading: string;
  error: string;
  interval: string;
  settingsLabel: string;
  instructions: string;
}

export const zh: Strings = {
  appTitle: "AkiForensics 本地工作台",
  cases: "案件",
  settings: "设置",
  importAudio: "导入音频",
  chooseFile: "选择音频文件",
  modeInvestigation: "调查模式（可见分析结果）",
  modeReview: "独立复核模式（隐藏分析结果）",
  importAction: "导入并归档",
  emptyCases: "还没有案件。导入一个音频开始。",
  statusImported: "已导入",
  statusAnalyzing: "分析中",
  statusReady: "可继续检查",
  statusReviewing: "人工复核中",
  statusComplete: "已出结果",
  startAnalysis: "开始自动分析",
  analysisRunning: "自动分析进行中：",
  analysisFailed: "分析失败",
  stageLabels: {
    probe: "读取文件信息",
    decode: "解码音频",
    measure: "测量时序与频谱",
    plots: "生成图表",
    scope: "准备复核区间",
    serialize: "整理结果",
    queued: "排队中",
    done: "完成",
  },
  verdict: "当前判断",
  legs: "测量链",
  alternatives: "仍存在的替代解释",
  disclaimer: "结论为证据加权假设，不代表已校准的 AI 概率。",
  reviewOffer: "建议下一步复核",
  startReview: "开始复核",
  ignoreOffer: "暂不复核",
  tasks: "复核任务",
  resume: "继续此任务",
  skip: "跳过此任务",
  prepared: "已准备好，进入提供材料",
  stepPrepare: "准备",
  stepMaterial: "提供材料",
  stepConfirm: "确认观察",
  copyLocation: "复制文件位置",
  copyInterval: "复制区间时间",
  copied: "已复制",
  attachMaterial: "添加截图或测量文件",
  attachedCount: "已提供材料：",
  confirmPending: "截图识别将在材料上传后生成待确认草稿。",
  backToCase: "返回案件",
  providerTitle: "模型 API 设置",
  baseUrl: "接口地址",
  modelId: "模型名称",
  apiKey: "API Key（仅保存到系统凭据库）",
  save: "保存设置",
  saved: "已保存",
  keyNeverStored: "Key 不会写入项目文件或数据库，也不会回显。",
  staleRefresh: "案件已在别处更新，已刷新到最新版本。",
  loading: "加载中…",
  error: "请求失败",
  interval: "区间",
  settingsLabel: "测量设置",
  instructions: "操作步骤",
};

export const en: Strings = {
  appTitle: "AkiForensics Workbench",
  cases: "Cases",
  settings: "Settings",
  importAudio: "Import audio",
  chooseFile: "Choose audio file",
  modeInvestigation: "Investigation (results visible)",
  modeReview: "Independent review (results hidden)",
  importAction: "Import and keep a copy",
  emptyCases: "No cases yet. Import audio to begin.",
  statusImported: "Imported",
  statusAnalyzing: "Analyzing",
  statusReady: "Ready to inspect",
  statusReviewing: "In review",
  statusComplete: "Results ready",
  startAnalysis: "Start automatic analysis",
  analysisRunning: "Analysis running: ",
  analysisFailed: "Analysis failed",
  stageLabels: {
    probe: "reading file", decode: "decoding audio",
    measure: "measuring timing and spectrum", plots: "generating plots",
    scopes: "preparing review interval", serialize: "compacting results",
    queued: "queued", done: "done",
  },
  verdict: "Current assessment",
  legs: "Measurements",
  alternatives: "Standing alternative explanations",
  disclaimer: "Verdicts are evidence-weighted hypotheses, not calibrated AI probabilities.",
  reviewOffer: "Suggested next check",
  startReview: "Start review",
  ignoreOffer: "Skip for now",
  tasks: "Review tasks",
  resume: "Resume this task",
  skip: "Skip this task",
  prepared: "Prepared — provide material",
  stepPrepare: "Prepare",
  stepMaterial: "Provide material",
  stepConfirm: "Confirm observation",
  copyLocation: "Copy file location",
  copyInterval: "Copy interval",
  copied: "Copied",
  attachMaterial: "Add screenshots or measurement file",
  attachedCount: "Material attached: ",
  confirmPending: "Screenshot extraction will create a draft after upload.",
  backToCase: "Back to case",
  providerTitle: "Model API settings",
  baseUrl: "Base URL",
  modelId: "Model ID",
  apiKey: "API key (stored in the OS credential store only)",
  save: "Save settings",
  saved: "Saved",
  keyNeverStored: "The key is never written to project files or the database, and is never echoed back.",
  staleRefresh: "This case changed elsewhere; refreshed to the latest revision.",
  loading: "Loading…",
  error: "Request failed",
  interval: "Interval",
  settingsLabel: "Measurement settings",
  instructions: "Steps",
};
