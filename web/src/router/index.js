import { route } from 'quasar/wrappers';
import {
  createMemoryHistory,
  createRouter,
  createWebHashHistory,
  createWebHistory,
} from 'vue-router';
import { api, trySilentRefresh } from '@/boot/api';
import { isShareViewPath } from '@/utils/shareView';
import routes from './routes';
import { useAuthStore } from '@/stores/auth';

export default route(function (/* ctx */) {
  const createHistory = import.meta.env.QUASAR_SERVER
    ? createMemoryHistory
    : import.meta.env.QUASAR_VUE_ROUTER_MODE === 'history'
      ? createWebHistory
      : createWebHashHistory;

  const Router = createRouter({
    scrollBehavior: () => ({ left: 0, top: 0 }),
    routes,
    history: createHistory(import.meta.env.QUASAR_VUE_ROUTER_BASE),
  });

  Router.beforeEach(async (to) => {
    const token = localStorage.getItem('sw_access_token')
    // The read-only crew view is reached by a share token in the URL, never by a user session,
    // so it must pass the guard without a login.
    const publicRoutes = ['/login', '/setup', '/display']
    const isPublicShareView = isShareViewPath(to.path)

    // an invite / password reset link is opened by someone with no account (or no password) yet
    const isInviteLink = to.path.startsWith('/invite/')

    if (publicRoutes.includes(to.path) || isPublicShareView || isInviteLink) {
      return true
    }

    if (!token) {
      try {
        const { data } = await api.get('/auth/bootstrap-status')
        if (data.setup_needed) {
          return { path: '/setup' }
        }
      } catch {
        /* backend unreachable; send to login */
      }
      // The refresh cookie may still hold a session (the access token was lost, or the app was
      // closed long enough for it to be dropped): use it rather than asking to sign in again.
      if (await trySilentRefresh()) {
        await useAuthStore().fetchMe();
        return true;
      }
      // come back here after signing in (a shared job link opened while signed out)
      return to.fullPath && to.fullPath !== '/'
        ? { path: '/login', query: { redirect: to.fullPath } }
        : { path: '/login' }
    }

    if (to.path === '/') {
      try {
        const { data } = await api.get('/auth/bootstrap-status')
        if (data.setup_needed) {
          return { path: '/setup' }
        }
      } catch {
        /* backend unreachable; allow through */
      }
    }

    return true
  });

  return Router;
});
