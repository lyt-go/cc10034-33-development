import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import PilotDeployView from '@/views/PilotDeployView.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/pilot', redirect: '/pilot_deploy' },
    { path: '/pilot_deploy', name: 'pilot-deploy', component: PilotDeployView },
    { path: '/pilot-deploy', name: 'pilot-deploy-dash', component: PilotDeployView },
    { path: '/pilot_release', name: 'pilot-release', component: PilotDeployView },
    { path: '/pilot-release', name: 'pilot-release-hyphen', component: PilotDeployView },
    { path: '/pilot-releases', name: 'pilot-releases', component: PilotDeployView },
    { path: '/deploy_policy/pilot', name: 'deploy-policy-pilot', component: PilotDeployView },
    { path: '/deploy_policy/pilot-release', name: 'deploy-policy-pilot-release', component: PilotDeployView },
    { path: '/deploy_policy/pilot_release', name: 'deploy-policy-pilot-release-underscore', component: PilotDeployView },
    { path: '/deploy-policy/pilot', name: 'deploy-policy-hyphen-pilot', component: PilotDeployView },
    { path: '/strategy-deploy/pilot', redirect: '/pilot_deploy' },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
