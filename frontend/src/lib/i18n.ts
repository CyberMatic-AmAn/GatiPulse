import type { Language } from "@/types/gatipulse";

export const UI_COPY = {
  en: {
    brandSubtitle: "ICCC Traffic Command Co-Pilot",
    navOverview: "Command Overview",
    navFeeds: "Setup & Feeds",
    wsLive: "LIVE WS · 1s",
    wsConnecting: "CONNECTING",
    wsReconnecting: "RECONNECTING",
    wsOffline: "BACKEND OFFLINE",
    activeFeeds: "Active Feeds",
    emergencyCorridors: "Emergency Corridors",
    priorityQueueTitle: "Top 3 Congested Junctions",
    priorityQueueDesc:
      "Highest live congestion scores across active camera feeds. Click any card for lane telemetry and signal overrides.",
    viewActionPlan: "View Action Plan",
    bottleneckLane: "Bottleneck Approach",
    livePcu: "Live PCU",
    congestionScore: "Congestion Score",
    mapTitle: "City Junction Status Map",
    mapDesc: "OpenStreetMap live pins colored by real-time congestion severity. Click a pin to inspect.",
    actionFeedTitle: "Adaptive Signal & Incident Feed",
    signalRecommendations: "Adaptive Signal Deltas",
    incidentAlerts: "Constable Dispatch Queue",
    dispatchConstable: "Dispatch Constable",
    acknowledge: "Acknowledge",
    acknowledged: "Dispatched",
    noActiveFeedsTitle: "No Active Video Feeds Connected",
    noActiveFeedsBody:
      "GatiPulse does not simulate fake traffic counts. Register a junction with an RTSP camera URL or upload a real .mp4 traffic clip to start live detection and PCU optimization.",
    registerJunctionBtn: "Register Junction",
    uploadVideoBtn: "Upload Traffic Video",
    awaitingFeedLabel: "Awaiting Feed",
    statusNormal: "Normal",
    statusBuilding: "Building",
    statusSevere: "Severe",
    statusAwaiting: "Awaiting Feed",
    statusError: "Stream Error",
    statusModelMissing: "Weights Missing",
    backToOverview: "Back to Command Overview",
    laneOverlayOn: "Lane Overlay On",
    laneOverlayOff: "Lane Overlay Off",
    pcuBreakdownTitle: "Per-Lane PCU Breakdown",
    signalComparisonTitle: "Baseline vs. Recommended Green Timing",
    triggerCorridorTitle: "Emergency Green Corridor",
    triggerCorridorBtn: "Trigger Green Corridor",
    clearCorridorBtn: "Clear Corridor",
    setupPanelTitle: "Camera Feed, Polygons & Baseline Timings",
    north: "Northbound",
    south: "Southbound",
    east: "Eastbound",
    west: "Westbound",
    navConstable: "Constable App",
    constableHeaderTitle: "GatiPulse Field",
    constableHeaderSub: "Traffic Constable Co-Pilot",
    constableSelectJunction: "Assigned Intersection",
    constableNoJunctions:
      "No intersections registered yet. Ask the control room to register a junction in Setup & Feeds.",
    constableAllClearTitle: "All clear — waiting for live control room alerts",
    constableAllClearBody:
      "No active incidents or emergency corridors at this intersection right now.",
    constableAwaitingFeedNote:
      "Camera feed is currently awaiting signal; dispatch alerts will appear automatically once live.",
    constableMarkResolved: "Mark Resolved",
    constableResolving: "Updating...",
    constableSyncNow: "Sync",
    constableLiveSignal: "Live Signal Guidance",
    constableAlertCorridor: "EMERGENCY CORRIDOR",
    constableAlertStalled: "STALLED VEHICLE",
    constableAlertSpillback: "SEVERE SPILLBACK",
    constableAlertDropout: "CAMERA OFFLINE",
    constableAlertOther: "TRAFFIC ALERT",
    constablePatchyNetwork: "Weak / Offline Connection — Retrying...",
  },
  hi: {
    brandSubtitle: "ICCC यातायात नियंत्रण सह-पायलट",
    navOverview: "कमांड ओवरव्यू",
    navFeeds: "फ़ीड सेटअप",
    wsLive: "लाइव WS · 1s",
    wsConnecting: "कनेक्ट हो रहा है",
    wsReconnecting: "पुनः कनेक्ट",
    wsOffline: "बैकएंड ऑफ़लाइन",
    activeFeeds: "सक्रिय फ़ीड",
    emergencyCorridors: "आपातकालीन कॉरिडोर",
    priorityQueueTitle: "शीर्ष 3 भीड़भाड़ वाले जंक्शन",
    priorityQueueDesc:
      "सक्रिय कैमरा फ़ीड से वास्तविक भीड़भाड़ स्कोर। लेन विवरण और सिग्नल बदलाव के लिए जंक्शन चुनें।",
    viewActionPlan: "कार्य योजना देखें",
    bottleneckLane: "मुख्य जाम दिशा",
    livePcu: "लाइव PCU",
    congestionScore: "भीड़ स्कोर",
    mapTitle: "शहर जंक्शन मानचित्र",
    mapDesc: "लाइव भीड़ स्तर के अनुसार रंगीन पिन। विवरण देखने के लिए पिन पर क्लिक करें।",
    actionFeedTitle: "अनुकूली सिग्नल व घटना फ़ीड",
    signalRecommendations: "अनुकूली सिग्नल बदलाव",
    incidentAlerts: "सिपाही डिस्पैच कतार",
    dispatchConstable: "सिपाही भेजें",
    acknowledge: "पुष्टि करें",
    acknowledged: "भेजा गया",
    noActiveFeedsTitle: "कोई सक्रिय वीडियो फ़ीड नहीं है",
    noActiveFeedsBody:
      "GatiPulse नकली ट्रैफ़िक डेटा नहीं दिखाता। लाइव पहचान और PCU गणना शुरू करने के लिए RTSP कैमरा जोड़ें या वास्तविक .mp4 क्लिप अपलोड करें।",
    registerJunctionBtn: "जंक्शन पंजीकृत करें",
    uploadVideoBtn: "ट्रैफ़िक वीडियो अपलोड करें",
    awaitingFeedLabel: "फ़ीड प्रतीक्षारत",
    statusNormal: "सामान्य",
    statusBuilding: "बढ़ता दबाव",
    statusSevere: "गंभीर जाम",
    statusAwaiting: "फ़ीड प्रतीक्षारत",
    statusError: "स्ट्रीम त्रुटि",
    statusModelMissing: "मॉडल अनुपस्थित",
    backToOverview: "कमांड ओवरव्यू पर लौटें",
    laneOverlayOn: "लेन ओवरले चालू",
    laneOverlayOff: "लेन ओवरले बंद",
    pcuBreakdownTitle: "प्रत्येक लेन का PCU विवरण",
    signalComparisonTitle: "बेसलाइन बनाम अनुशंसित ग्रीन टाइमिंग",
    triggerCorridorTitle: "आपातकालीन ग्रीन कॉरिडोर",
    triggerCorridorBtn: "ग्रीन कॉरिडोर चालू करें",
    clearCorridorBtn: "कॉरिडोर बंद करें",
    setupPanelTitle: "कैमरा फ़ीड, पॉलीगॉन व बेसलाइन टाइमर",
    north: "उत्तर मार्ग",
    south: "दक्षिण मार्ग",
    east: "पूर्व मार्ग",
    west: "पश्चिम मार्ग",
    navConstable: "सिपाही ऐप",
    constableHeaderTitle: "GatiPulse फील्ड",
    constableHeaderSub: "ट्रैफिक सिपाही ड्यूटी पैनल",
    constableSelectJunction: "नियुक्त चौराहा चुनें",
    constableNoJunctions:
      "अभी कोई चौराहा पंजीकृत नहीं है। कंट्रोल रूम से जंक्शन जोड़ने को कहें।",
    constableAllClearTitle: "सब सामान्य है — कंट्रोल रूम अलर्ट की प्रतीक्षा है",
    constableAllClearBody:
      "इस चौराहे पर अभी कोई सक्रिय घटना या आपातकालीन कॉरिडोर अलर्ट नहीं है।",
    constableAwaitingFeedNote:
      "कैमरा फ़ीड अभी प्रतीक्षारत है; लाइव होते ही अलर्ट अपने आप दिखेंगे।",
    constableMarkResolved: "हल हो गया",
    constableResolving: "भेजा जा रहा है...",
    constableSyncNow: "रिफ्रेश",
    constableLiveSignal: "लाइव सिग्नल निर्देश",
    constableAlertCorridor: "आपातकालीन कॉरिडोर",
    constableAlertStalled: "रुका हुआ वाहन",
    constableAlertSpillback: "गंभीर जाम",
    constableAlertDropout: "कैमरा बंद",
    constableAlertOther: "ट्रैफिक अलर्ट",
    constablePatchyNetwork: "कमज़ोर / बंद नेटवर्क — पुनः प्रयास जारी...",
  },
} as const;

export function getCopy(lang: Language) {
  return UI_COPY[lang];
}

export function translateLane(lane: string, lang: Language): string {
  const copy = UI_COPY[lang];
  switch (lane) {
    case "North":
      return copy.north;
    case "South":
      return copy.south;
    case "East":
      return copy.east;
    case "West":
      return copy.west;
    default:
      return lane;
  }
}
