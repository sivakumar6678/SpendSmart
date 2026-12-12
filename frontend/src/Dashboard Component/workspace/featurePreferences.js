export const optionalFeatures = {
  schedules: 'Recurring entries', categories: 'Category charts', budgets: 'Budgets', goals: 'Savings goals',
  reports: 'Monthly reports', insights: 'Insights', achievements: 'Achievements', allocation: 'Income allocation',
  planned: 'Planned expenses & calendar', analytics: 'Analytics',
};
export function readFeatures() {
  try {
    const saved = JSON.parse(localStorage.getItem('spendsmart-features') || '{}');
    return Object.fromEntries(Object.keys(optionalFeatures).map(key => [key, saved?.[key] !== false]));
  } catch {
    return Object.fromEntries(Object.keys(optionalFeatures).map(key => [key, true]));
  }
}
