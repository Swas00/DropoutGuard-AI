import { DashboardStats, Student, RiskAnalysisResponse, Intervention } from './api';
import snapshot from './offlineSnapshot.json';

// ==========================================================================
// Offline fallback data
//
// Used only when the API is unreachable. It is a snapshot of the SIMULATED demo
// cohort as scored by the ML service (see backend/scripts/export-offline-snapshot.js),
// not hand-written numbers. Regenerate it after changing the cohort or the model.
// ==========================================================================

export const OFFLINE_SNAPSHOT_NOTE = `Offline snapshot of the simulated demo cohort (${snapshot.students.length} of ${snapshot.totalInCohort} students).`;

export const DEFAULT_DASHBOARD_STATS = snapshot.dashboard as unknown as DashboardStats;

export const DEFAULT_STUDENTS = snapshot.students as unknown as Student[];

const SNAPSHOT_RISK = snapshot.risk as unknown as Record<string, RiskAnalysisResponse>;

export const DEFAULT_BENCHMARK_RISK: RiskAnalysisResponse = SNAPSHOT_RISK['STU1024'];

export function getMockStudentRisk(id: string): RiskAnalysisResponse {
  const key = id.toUpperCase();
  if (SNAPSHOT_RISK[key]) return SNAPSHOT_RISK[key];

  const found = DEFAULT_STUDENTS.find(s => s.studentId.toUpperCase() === key);
  if (found) {
    return {
      success: true,
      studentId: found.studentId,
      name: found.name,
      course: found.course,
      semester: found.semester,
      riskScore: found.riskScore,
      riskProbability: found.riskScore / 100,
      riskLevel: found.riskLevel,
      factors: [],
      timeline: [],
      academicDetails: {
        currentGpa: found.currentGpa,
        previousGpa: found.previousGpa,
        gpaTrend: found.gpaTrend || 0,
        attendance: found.attendance,
        assignmentRate: found.assignmentRate,
        internalMarks: found.internalMarks,
        backlogs: found.backlogs,
        engagement: found.engagement
      },
      disclaimer: DEFAULT_BENCHMARK_RISK.disclaimer
    };
  }
  return { ...DEFAULT_BENCHMARK_RISK, studentId: id, name: `Student ${id}` };
}

export const DEFAULT_INTERVENTIONS = snapshot.interventions as unknown as Intervention[];

export function getFilteredMockStudents(params: {
  page?: number;
  limit?: number;
  search?: string;
  riskLevel?: string;
  course?: string;
  semester?: string;
  sortBy?: string;
  sortOrder?: string;
}) {
  const {
    page = 1,
    limit = 15,
    search = '',
    riskLevel = 'ALL',
    course = 'ALL',
    semester = 'ALL',
    sortBy = 'riskScore',
    sortOrder = 'desc'
  } = params;

  let filtered = [...DEFAULT_STUDENTS];

  if (search) {
    const q = search.toLowerCase();
    filtered = filtered.filter(
      s => s.studentId.toLowerCase().includes(q) || s.name.toLowerCase().includes(q)
    );
  }

  if (riskLevel && riskLevel !== 'ALL') {
    filtered = filtered.filter(s => s.riskLevel.toUpperCase() === riskLevel.toUpperCase());
  }

  if (course && course !== 'ALL') {
    filtered = filtered.filter(s => s.course.toLowerCase().includes(course.toLowerCase()));
  }

  if (semester && semester !== 'ALL') {
    filtered = filtered.filter(s => s.semester.toString() === semester.toString());
  }

  filtered.sort((a: any, b: any) => {
    let valA = a[sortBy] ?? 0;
    let valB = b[sortBy] ?? 0;
    if (typeof valA === 'string') {
      valA = valA.toLowerCase();
      valB = valB.toLowerCase();
    }
    if (valA < valB) return sortOrder === 'asc' ? -1 : 1;
    if (valA > valB) return sortOrder === 'asc' ? 1 : -1;
    return 0;
  });

  const total = filtered.length;
  const startIndex = (page - 1) * limit;
  const paginated = filtered.slice(startIndex, startIndex + limit);

  return {
    total,
    page,
    limit,
    totalPages: Math.max(1, Math.ceil(total / limit)),
    students: paginated
  };
}

export const DEFAULT_LMS_CONNECTORS: any[] = [
  {
    id: 'canvas',
    name: 'Instructure Canvas LMS',
    shortName: 'Canvas LMS',
    protocol: 'LTI 1.3 Advantage (IMS Global)',
    icon: 'Layers',
    color: '#e11d48',
    endpointUrl: 'https://canvas.apex.edu/api/v1',
    clientId: 'apex-lti-canvas-prod-2026',
    tokenMasked: 'canvas_sec_••••••••••••••••92a4',
    courseIds: ['CS-301', 'CS-302', 'IT-204', 'EC-401', 'ME-305'],
    autoSyncInterval: 'Every 6 Hours',
    status: 'CONNECTED',
    lastSyncTime: new Date(Date.now() - 2 * 3600000).toISOString(),
    lastSyncStatus: 'SUCCESS (32 records updated)',
    syncedCount: 850
  },
  {
    id: 'moodle',
    name: 'Moodle Academic Workspace',
    shortName: 'Moodle LMS',
    protocol: 'REST WebServices v2 (Token Auth)',
    icon: 'BookOpen',
    color: '#f59e0b',
    endpointUrl: 'https://moodle.apex.edu/webservice/rest/server.php',
    clientId: 'moodle-ws-client-01',
    tokenMasked: 'mdl_tkn_••••••••••••••••4f81',
    courseIds: ['CS-101', 'EE-201', 'CE-302'],
    autoSyncInterval: 'Daily at 02:00 UTC',
    status: 'CONNECTED',
    lastSyncTime: new Date(Date.now() - 14 * 3600000).toISOString(),
    lastSyncStatus: 'SUCCESS (18 records updated)',
    syncedCount: 240
  },
  {
    id: 'google_classroom',
    name: 'Google Classroom for Higher Ed',
    shortName: 'Classroom',
    protocol: 'Google Workspace Education OAuth 2.0',
    icon: 'GraduationCap',
    color: '#10b981',
    endpointUrl: 'https://classroom.googleapis.com/v1',
    clientId: '984712039481-apexedu.apps.googleusercontent.com',
    tokenMasked: 'ya29.a0AfH••••••••••••••••c19b',
    courseIds: ['HUM-102', 'MATH-201'],
    autoSyncInterval: 'Daily at 04:00 UTC',
    status: 'CONNECTED',
    lastSyncTime: new Date(Date.now() - 8 * 3600000).toISOString(),
    lastSyncStatus: 'SUCCESS (12 records updated)',
    syncedCount: 160
  },
  {
    id: 'banner',
    name: 'Ellucian Banner SIS',
    shortName: 'Banner SIS',
    protocol: 'Ellucian Ethos API / JDBC Adapter',
    icon: 'Building2',
    color: '#6366f1',
    endpointUrl: 'https://banner.apex.edu:8443/api/ethos',
    clientId: 'banner-ethos-apex-sys',
    tokenMasked: 'ethos_key_••••••••••••••••77dd',
    courseIds: ['ALL_ACTIVE_SECTIONS'],
    autoSyncInterval: 'Real-time Webhook Stream',
    status: 'CONNECTED',
    lastSyncTime: new Date(Date.now() - 45 * 60000).toISOString(),
    lastSyncStatus: 'SUCCESS (Full Registry Sync)',
    syncedCount: 1250
  }
];

export const DEFAULT_LMS_HISTORY: any[] = [
  {
    id: 'SYNC-001',
    provider: 'canvas',
    providerName: 'Instructure Canvas LMS',
    timestamp: new Date(Date.now() - 2 * 3600000).toISOString(),
    status: 'SUCCESS',
    recordsProcessed: 32,
    attendanceDeltaAvg: '+1.4%',
    assignmentRateDeltaAvg: '+2.8%',
    riskTransitions: { toCritical: 0, toLow: 3, unchanged: 29 },
    message: 'Telemetry ingest complete. 3 students improved from Medium to Low risk.'
  },
  {
    id: 'SYNC-002',
    provider: 'banner',
    providerName: 'Ellucian Banner SIS',
    timestamp: new Date(Date.now() - 24 * 3600000).toISOString(),
    status: 'SUCCESS',
    recordsProcessed: 1250,
    attendanceDeltaAvg: '0.0%',
    assignmentRateDeltaAvg: '+0.4%',
    riskTransitions: { toCritical: 1, toLow: 2, unchanged: 1247 },
    message: 'Scheduled nightly census sync completed without schema errors.'
  }
];

