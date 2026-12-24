import base from '../../playwright.config.js';

export default {
  ...base,
  testDir: '..',
  testMatch: ['**/browser/*.spec.js', '**/acceptance/browser/*.spec.js'],
  outputDir: '../../test-results',
  reporter: 'list',
  snapshotPathTemplate: '{testDir}/browser/screenshots/{projectName}/{arg}{ext}',
};
