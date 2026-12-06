import {viewerPreferences} from './view-preferences.js';
// Preferences contain only non-secret workspace controls; migration never starts work.
export function normalizePreference(value) {
  const v = value && typeof value === 'object' ? value : {};
  const current = v.version === 3;
  const old = v.version === 2;
  return {
    version: 3,
    ...(Object.keys(viewerPreferences(v.viewer)).length?{viewer:viewerPreferences(v.viewer)}:{}),
    autoIncrementalUpdate: current ? v.autoIncrementalUpdate === true : old && v.autoIncremental === true && v.autoUpdateFeatures === true,
    experimentalEngine: (current || old) && v.experimentalEngine === true,
    modelConcurrency: Number.isInteger(v.modelConcurrency) && v.modelConcurrency >= 1 && v.modelConcurrency <= 8 ? v.modelConcurrency : 2,
    migrationPending: current ? v.migrationPending === true : old,
    ...((old || current && v.migrationFrom) ? { migrationFrom: { autoIncremental: (old ? v : v.migrationFrom).autoIncremental === true, autoUpdateFeatures: (old ? v : v.migrationFrom).autoUpdateFeatures === true } } : {}),
  };
}
export function publicPreference(value) {
  const v = normalizePreference(value);
  return { autoIncrementalUpdate: v.autoIncrementalUpdate, experimentalEngine: v.experimentalEngine, autoUpdate: v.autoIncrementalUpdate };
}
