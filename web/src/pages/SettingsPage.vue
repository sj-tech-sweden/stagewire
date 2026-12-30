<template>
  <q-page class="q-pa-md">
    <div
      v-if="!isAdmin"
      class="text-center q-mt-xl text-grey"
      data-testid="admins-only"
    >
      {{ t('common.adminsOnly') }}
    </div>

    <template v-else>
      <EcPageHeader :title="t('settings.title')" />

      <q-tabs
        v-model="tab"
        class="text-primary"
        align="left"
      >
        <q-tab
          name="users"
          :label="t('settings.users.title')"
        />
        <q-tab
          name="sso"
          :label="t('settings.sso.title')"
        />
        <q-tab
          name="company"
          :label="t('settings.company.title')"
        />
        <q-tab
          name="stockwire"
          :label="t('settings.stockwire.title')"
          data-testid="settings-tab-stockwire"
        />
        <q-tab
          name="netbox"
          :label="t('settings.netbox.title')"
          data-testid="settings-tab-netbox"
        />
        <q-tab
          name="gdtf"
          :label="t('gdtfShare.title')"
          data-testid="settings-tab-gdtf"
        />
        <q-tab
          name="templates"
          :label="t('channelTemplates.title')"
          data-testid="settings-tab-templates"
        />
      </q-tabs>
      <q-separator />

      <q-tab-panels
        v-model="tab"
        animated
      >
        <!-- USERS -->
        <q-tab-panel name="users">
          <div class="row items-center q-mb-md">
            <div class="text-subtitle1">
              {{ t('settings.users.title') }}
            </div>
            <q-space />
            <q-btn
              flat
              color="primary"
              icon="person_add"
              class="q-mr-sm"
              :label="t('settings.users.invite')"
              data-testid="user-invite"
              @click="openInvite"
            />
            <q-btn
              color="primary"
              icon="add"
              :label="t('settings.users.newUser')"
              @click="openCreateUser"
            />
          </div>

          <q-list
            v-if="$q.screen.lt.sm"
            separator
            class="q-mt-sm"
          >
            <q-card
              v-for="u in users"
              :key="u.id"
              flat
              bordered
              class="q-ma-xs q-pa-xs"
            >
              <q-card-section>
                <div class="text-subtitle2">
                  {{ u.email }}
                </div>
                <div class="text-caption text-grey-7">
                  {{ userName(u) }}
                </div>
                <EcStatusChip
                  class="q-mt-xs"
                  :tone="u.is_active ? 'success' : 'neutral'"
                >
                  {{ u.is_active ? t('settings.users.isActive') : t('settings.users.isInactive') }}
                </EcStatusChip>
                <div class="text-caption q-mt-xs">
                  {{ t('settings.users.role') }}: {{ roleName(u.role) }}
                </div>
              </q-card-section>
              <q-card-actions align="right">
                <q-btn
                  dense
                  flat
                  round
                  icon="edit"
                  :aria-label="t('app.actions.edit')"
                  @click="openEditUser(u)"
                />
                <q-btn
                  v-if="isLocalUser(u)"
                  dense
                  flat
                  round
                  icon="lock_reset"
                  :aria-label="t('settings.users.resetLink')"
                  data-testid="user-reset-link"
                  @click="makeResetLink(u)"
                >
                  <q-tooltip>{{ t('settings.users.resetLink') }}</q-tooltip>
                </q-btn>
                <q-btn
                  dense
                  flat
                  round
                  icon="delete"
                  :aria-label="t('app.actions.delete')"
                  color="negative"
                  data-testid="user-delete"
                  @click="deleteUser(u)"
                />
              </q-card-actions>
            </q-card>
          </q-list>

          <AdaptiveTable
            v-else
            table-id="settings-users"
            :rows="users"
            :columns="userColumns"
            row-key="id"
            :loading="usersLoading"
            flat
            bordered
          >
            <template #body-cell-active="props">
              <q-td>
                <EcStatusChip
                  :tone="props.value ? 'success' : 'neutral'"
                >
                  {{ props.value ? t('settings.users.isActive') : t('settings.users.isInactive') }}
                </EcStatusChip>
              </q-td>
            </template>
            <template #body-cell-actions="props">
              <q-td>
                <q-btn
                  flat
                  dense
                  icon="edit"
                  :aria-label="t('app.actions.edit')"
                  @click="openEditUser(props.row)"
                />
                <q-btn
                  v-if="isLocalUser(props.row)"
                  flat
                  dense
                  icon="lock_reset"
                  :aria-label="t('settings.users.resetLink')"
                  data-testid="user-reset-link"
                  @click="makeResetLink(props.row)"
                >
                  <q-tooltip>{{ t('settings.users.resetLink') }}</q-tooltip>
                </q-btn>
                <q-btn
                  flat
                  dense
                  icon="delete"
                  :aria-label="t('app.actions.delete')"
                  color="negative"
                  data-testid="user-delete"
                  @click="deleteUser(props.row)"
                />
              </q-td>
            </template>
          </AdaptiveTable>

          <AppDialog
            v-model="userDialog"
            :title="editingUser ? t('settings.users.editUser') : t('settings.users.newUser')"
            size="sm"
          >
            <div class="q-gutter-md">
              <q-input
                v-model="userForm.email"
                outlined
                :label="t('settings.users.email')"
                type="email"
                autofocus
              />
              <div class="row q-gutter-sm">
                <q-input
                  v-model="userForm.first_name"
                  outlined
                  class="col"
                  :label="t('auth.setup.firstName')"
                />
                <q-input
                  v-model="userForm.last_name"
                  outlined
                  class="col"
                  :label="t('auth.setup.lastName')"
                />
              </div>
              <PasswordField
                v-model="userForm.password"
                :label="editingUser ? t('settings.users.newPasswordOptional') : t('auth.login.password')"
                :dense="false"
                autocomplete="new-password"
                :hint="t('auth.setup.minLength')"
              />
              <q-select
                v-model="userForm.role"
                outlined
                :options="roleOptions"
                :label="t('settings.users.role')"
                emit-value
                map-options
              />
              <q-select
                v-model="userForm.preferred_language"
                outlined
                :options="languageOptions"
                :label="t('settings.users.language')"
                emit-value
                map-options
              />
              <q-toggle
                v-model="userForm.is_active"
                :label="t('settings.users.active')"
              />
            </div>
            <template #actions>
              <q-btn
                v-close-popup
                flat
                :label="t('app.actions.cancel')"
              />
              <q-btn
                unelevated
                :label="t('app.actions.save')"
                color="primary"
                :loading="savingUser"
                @click="saveUser"
              />
            </template>
          </AppDialog>

          <!-- Invite and password reset links not used yet. Stagewire sends no email, so the admin
               copies a link and passes it on; a link works once and until it expires. -->
          <div
            v-if="pendingLinks.length"
            class="q-mt-lg"
            data-testid="pending-links"
          >
            <div class="text-subtitle2 q-mb-sm">
              {{ t('settings.users.pendingLinks') }}
            </div>
            <q-list
              bordered
              separator
            >
              <q-item
                v-for="l in pendingLinks"
                :key="l.id"
              >
                <q-item-section>
                  <q-item-label>{{ l.email }}</q-item-label>
                  <q-item-label caption>
                    {{ l.purpose === 'reset' ? t('settings.users.kindReset') : t('settings.users.kindInvite', { role: l.role }) }}
                    · {{ t('settings.users.expires', { when: formatWhen(l.expires_at) }) }}
                  </q-item-label>
                </q-item-section>
                <q-item-section side>
                  <q-btn
                    flat
                    dense
                    color="negative"
                    icon="link_off"
                    :aria-label="t('settings.users.revoke')"
                    data-testid="link-revoke"
                    @click="revokeLink(l)"
                  >
                    <q-tooltip>{{ t('settings.users.revoke') }}</q-tooltip>
                  </q-btn>
                </q-item-section>
              </q-item>
            </q-list>
          </div>

          <AppDialog
            v-model="inviteDialog"
            :title="t('settings.users.invite')"
            size="sm"
          >
            <div class="q-gutter-md">
              <div class="text-caption text-grey-7">
                {{ t('settings.users.inviteHelp') }}
              </div>
              <q-input
                v-model="inviteForm.email"
                outlined
                :label="t('settings.users.email')"
                type="email"
                autofocus
                data-testid="invite-email-input"
              />
              <q-select
                v-model="inviteForm.role"
                outlined
                :options="roleOptions"
                :label="t('settings.users.role')"
                emit-value
                map-options
              />
            </div>
            <template #actions>
              <q-btn
                v-close-popup
                flat
                :label="t('app.actions.cancel')"
              />
              <q-btn
                unelevated
                color="primary"
                :label="t('settings.users.makeLink')"
                :disable="!inviteForm.email"
                :loading="makingLink"
                data-testid="invite-make"
                @click="makeInvite"
              />
            </template>
          </AppDialog>

          <AppDialog
            v-if="madeLink"
            v-model="linkDialog"
            :title="madeLink.purpose === 'reset' ? t('settings.users.resetLink') : t('settings.users.invite')"
          >
            <div class="q-gutter-sm">
              <div class="text-body2">
                {{ t('settings.users.linkFor', { email: madeLink.email }) }}
              </div>
              <CopyField
                :value="madeLink.url"
                :copy-label="t('workspace.share.copyLink')"
                data-testid="made-link"
              />
              <div class="text-caption text-grey-7">
                {{ t('settings.users.linkOnce', { when: formatWhen(madeLink.expires_at) }) }}
              </div>
            </div>
            <template #actions>
              <q-btn
                v-close-popup
                flat
                :label="t('app.actions.close')"
              />
            </template>
          </AppDialog>
        </q-tab-panel>

        <!-- SSO -->
        <q-tab-panel name="sso">
          <div class="text-subtitle1 q-mb-sm">
            {{ t('settings.sso.title') }}
          </div>
          <q-inner-loading :showing="ssoLoading" />
          <template v-if="ssoConfig">
            <q-card
              flat
              bordered
              class="q-pa-md q-mb-md"
            >
              <div class="row q-gutter-md items-center">
                <q-toggle
                  v-model="ssoConfig.enabled"
                  :label="t('settings.sso.enabled')"
                />
                <q-toggle
                  v-model="ssoConfig.auto_create_users"
                  :label="t('settings.sso.autoCreate')"
                />
                <q-toggle
                  v-model="ssoConfig.sync_roles_on_login"
                  :label="t('settings.sso.syncRoles')"
                />
                <q-select
                  v-model="ssoConfig.default_role"
                  outlined
                  :options="roleOptions"
                  :label="t('settings.sso.defaultRole')"
                  emit-value
                  map-options
                  class="col-2"
                />
              </div>

              <div class="text-subtitle2 q-mt-md">
                {{ t('settings.sso.groupRoleMap') }}
              </div>
              <div
                v-for="(row, idx) in groupMappings"
                :key="idx"
                class="row q-gutter-sm items-center q-mt-xs"
              >
                <q-input
                  v-model="row.group"
                  class="col"
                  :label="t('settings.sso.externalGroup')"
                  dense
                  outlined
                />
                <q-select
                  v-model="row.role"
                  class="col"
                  :options="roleOptions"
                  :label="t('settings.sso.appRole')"
                  emit-value
                  map-options
                  dense
                  outlined
                />
                <q-btn
                  flat
                  dense
                  icon="delete"
                  :aria-label="t('app.actions.delete')"
                  color="negative"
                  @click="groupMappings.splice(idx, 1)"
                />
              </div>
              <q-btn
                flat
                dense
                icon="add"
                color="primary"
                class="q-mt-sm"
                :label="t('settings.sso.addGroupMapping')"
                @click="groupMappings.push({ group: '', role: 'viewer' })"
              />
            </q-card>

            <!-- OIDC providers -->
            <q-card
              flat
              bordered
              class="q-pa-md q-mb-md"
            >
              <div class="row items-center q-mb-sm">
                <div class="text-subtitle2">
                  {{ t('settings.sso.oidcProviders') }}
                </div>
                <q-space />
                <q-btn
                  flat
                  dense
                  icon="add"
                  color="primary"
                  :label="t('settings.sso.addProvider')"
                  @click="openProvider('oidc')"
                />
              </div>
              <q-list
                v-if="ssoConfig.oidc_providers.length"
                dense
                bordered
                separator
              >
                <q-item
                  v-for="(p, i) in ssoConfig.oidc_providers"
                  :key="i"
                >
                  <q-item-section>{{ p.display_name || p.key }}</q-item-section>
                  <q-item-section side>
                    <div>
                      <q-btn
                        flat
                        dense
                        icon="edit"
                        :aria-label="t('app.actions.edit')"
                        @click="openProvider('oidc', i)"
                      />
                      <q-btn
                        flat
                        dense
                        icon="delete"
                        :aria-label="t('app.actions.delete')"
                        color="negative"
                        @click="ssoConfig.oidc_providers.splice(i, 1)"
                      />
                    </div>
                  </q-item-section>
                </q-item>
              </q-list>
              <div
                v-else
                class="text-grey text-caption"
              >
                {{ t('settings.users.noUsers') }}
              </div>
            </q-card>

            <!-- SAML providers -->
            <q-card
              flat
              bordered
              class="q-pa-md q-mb-md"
            >
              <div class="row items-center q-mb-sm">
                <div class="text-subtitle2">
                  {{ t('settings.sso.samlProviders') }}
                </div>
                <q-space />
                <q-btn
                  flat
                  dense
                  icon="add"
                  color="primary"
                  :label="t('settings.sso.addProvider')"
                  @click="openProvider('saml')"
                />
              </div>
              <q-list
                v-if="ssoConfig.saml_providers.length"
                dense
                bordered
                separator
              >
                <q-item
                  v-for="(p, i) in ssoConfig.saml_providers"
                  :key="i"
                >
                  <q-item-section>{{ p.display_name || p.key }}</q-item-section>
                  <q-item-section side>
                    <div>
                      <q-btn
                        flat
                        dense
                        icon="edit"
                        :aria-label="t('app.actions.edit')"
                        @click="openProvider('saml', i)"
                      />
                      <q-btn
                        flat
                        dense
                        icon="delete"
                        :aria-label="t('app.actions.delete')"
                        color="negative"
                        @click="ssoConfig.saml_providers.splice(i, 1)"
                      />
                    </div>
                  </q-item-section>
                </q-item>
              </q-list>
              <div
                v-else
                class="text-grey text-caption"
              >
                {{ t('settings.users.noUsers') }}
              </div>
            </q-card>

            <q-btn
              color="primary"
              :label="t('settings.sso.save')"
              :loading="savingSso"
              @click="saveSso"
            />
          </template>

          <!-- provider dialog -->
          <AppDialog
            v-model="providerDialog"
            :title="`${providerType === 'oidc' ? 'OIDC' : 'SAML'} — ${editingProviderIndex === null ? t('settings.sso.addProvider') : t('settings.sso.editProvider')}`"
          >
            <div class="q-gutter-md">
              <q-input
                v-model="providerForm.key"
                :label="t('settings.sso.providerKey')"
                dense
                outlined
              />
              <q-input
                v-model="providerForm.display_name"
                :label="t('settings.sso.displayName')"
                dense
                outlined
              />
              <q-toggle
                v-model="providerForm.enabled"
                :label="t('settings.users.active')"
              />
              <q-toggle
                v-model="providerForm.allow_auto_create"
                :label="t('settings.sso.allowAutoCreate')"
              />
              <template v-if="providerType === 'oidc'">
                <q-input
                  v-model="providerForm.issuer"
                  :label="t('settings.sso.issuer')"
                  dense
                  outlined
                />
                <q-input
                  v-model="providerForm.authorization_endpoint"
                  :label="t('settings.sso.authorizationEndpoint')"
                  dense
                  outlined
                />
                <q-input
                  v-model="providerForm.token_endpoint"
                  :label="t('settings.sso.tokenEndpoint')"
                  dense
                  outlined
                />
                <q-input
                  v-model="providerForm.jwks_uri"
                  :label="t('settings.sso.jwksUri')"
                  dense
                  outlined
                />
                <q-input
                  v-model="providerForm.client_id"
                  :label="t('settings.sso.clientId')"
                  dense
                  outlined
                />
                <PasswordField
                  v-model="providerForm.client_secret"
                  :label="t('settings.sso.clientSecret')"
                />
                <q-input
                  v-model="providerForm.scopes"
                  :label="t('settings.sso.scopes')"
                  dense
                  outlined
                />
                <q-input
                  v-model="providerForm.group_claim"
                  :label="t('settings.sso.groupClaim')"
                  dense
                  outlined
                />
                <q-input
                  v-model="providerForm.email_claim"
                  :label="t('settings.sso.emailClaim')"
                  dense
                  outlined
                />
                <q-input
                  v-model="providerForm.name_claim"
                  :label="t('settings.sso.nameClaim')"
                  dense
                  outlined
                />
                <q-input
                  v-model="providerForm.subject_claim"
                  :label="t('settings.sso.subjectClaim')"
                  dense
                  outlined
                />
              </template>
              <template v-else>
                <q-input
                  v-model="providerForm.idp_entity_id"
                  :label="t('settings.sso.idpEntityId')"
                  dense
                  outlined
                />
                <q-input
                  v-model="providerForm.idp_sso_url"
                  :label="t('settings.sso.idpSsoUrl')"
                  dense
                  outlined
                />
                <q-input
                  v-model="providerForm.idp_x509_cert"
                  :label="t('settings.sso.idpX509Cert')"
                  type="textarea"
                  dense
                  outlined
                  autogrow
                />
                <q-input
                  v-model="providerForm.sp_entity_id"
                  :label="t('settings.sso.spEntityId')"
                  dense
                  outlined
                />
                <q-input
                  v-model="providerForm.acs_url"
                  :label="t('settings.sso.acsUrl')"
                  dense
                  outlined
                />
                <q-input
                  v-model="providerForm.group_attribute"
                  :label="t('settings.sso.groupAttribute')"
                  dense
                  outlined
                />
                <q-input
                  v-model="providerForm.email_attribute"
                  :label="t('settings.sso.emailAttribute')"
                  dense
                  outlined
                />
                <q-input
                  v-model="providerForm.name_attribute"
                  :label="t('settings.sso.nameAttribute')"
                  dense
                  outlined
                />
                <q-input
                  v-model="providerForm.subject_attribute"
                  :label="t('settings.sso.subjectAttribute')"
                  dense
                  outlined
                />
              </template>
            </div>
            <template #actions>
              <q-btn
                v-close-popup
                flat
                :label="t('app.actions.cancel')"
              />
              <EcAsyncBtn
                unelevated
                :label="t('app.actions.save')"
                color="primary"
                :action="saveProvider"
              />
            </template>
          </AppDialog>
        </q-tab-panel>

        <!-- CHANNEL TEMPLATES (issue #323): what a plot item brings to the channel list -->
        <q-tab-panel name="templates">
          <ChannelTemplatesEditor />
        </q-tab-panel>

        <!-- COMPANY -->
        <q-tab-panel name="company">
          <div class="text-subtitle1 q-mb-sm">
            {{ t('settings.company.title') }}
          </div>
          <q-card
            flat
            bordered
            class="q-pa-md"
          >
            <div class="row q-gutter-sm items-center">
              <q-select
                v-model="companyLang"
                outlined
                :options="languageOptions"
                :label="t('settings.company.defaultLanguage')"
                emit-value
                map-options
                class="col-3"
              />
              <q-btn
                color="primary"
                :label="t('app.actions.save')"
                :loading="savingCompany"
                @click="saveCompany"
              />
            </div>
          </q-card>
        </q-tab-panel>
        <q-tab-panel name="stockwire">
          <div class="text-subtitle1 q-mb-sm">
            {{ t('settings.stockwire.title') }}
          </div>
          <q-card
            flat
            bordered
            class="q-pa-md"
          >
            <div
              class="column q-gutter-md"
              style="max-width: 520px"
            >
              <q-input
                v-model="stockwireBaseUrl"
                outlined
                :label="t('settings.stockwire.baseUrl')"
                placeholder="https://rental-api.sj-tech.se"
              />
              <q-input
                v-model="stockwirePublicUrl"
                outlined
                :label="t('stockwire.publicUrl')"
                :hint="t('stockwire.publicUrlHint')"
                placeholder="http://host.docker.internal:8010"
              />
              <q-input
                v-model="stockwireApiKey"
                outlined
                :label="t('settings.stockwire.apiKey')"
                :type="stockwireShowKey ? 'text' : 'password'"
                :hint="t('settings.stockwire.apiKeyHint')"
                :disable="stockwireHasKey && !stockwireShowKey"
              />
              <div class="row items-center q-gutter-sm">
                <q-toggle
                  v-model="stockwireEnabled"
                  :label="t('settings.stockwire.enabled')"
                />
                <q-toggle
                  v-if="stockwireHasKey"
                  v-model="stockwireShowKey"
                  :label="t('settings.stockwire.showKey')"
                />
              </div>
              <div class="row q-gutter-sm items-center">
                <q-btn
                  color="primary"
                  :label="t('app.actions.save')"
                  :loading="savingStockwire"
                  @click="saveStockwire"
                />
                <q-btn
                  outline
                  color="primary"
                  :label="t('settings.stockwire.test')"
                  :loading="testingStockwire"
                  @click="testStockwire"
                />
                <q-btn
                  color="positive"
                  icon="link"
                  :label="t('stockwire.connectRental')"
                  :loading="connectingRental"
                  @click="connectRental"
                />
                <EcStatusChip
                  v-if="connectResult"
                  :icon="connectResult.ok ? 'check' : 'error'"
                  :tone="connectResult.ok ? 'success' : 'danger'"
                >
                  {{ connectResultText }}
                </EcStatusChip>
                <EcStatusChip
                  v-if="testResult"
                  :icon="testResult.ok ? 'check' : 'error'"
                  :tone="testResult.ok ? 'success' : 'danger'"
                >
                  {{ testResult.ok ? `${testResult.latency_ms} ms` : testResult.detail }}
                </EcStatusChip>
              </div>
            </div>
          </q-card>

          <!-- #293: Stagewire venues remembered as a rental venue (the answer to the venue
               question). A list, not a table, so it reads the same on a phone. -->
          <div class="text-subtitle1 q-mt-lg q-mb-sm">
            {{ t('stockwire.venueLinks') }}
          </div>
          <div class="text-caption text-grey-7 q-mb-sm">
            {{ t('stockwire.venueLinksHint') }}
          </div>
          <q-card
            flat
            bordered
            data-testid="venue-links"
          >
            <q-list separator>
              <q-item
                v-for="row in venueLinks"
                :key="row.venue_id"
                data-testid="venue-link-row"
              >
                <q-item-section>
                  <q-item-label>{{ row.venue_name }}</q-item-label>
                  <q-item-label caption>
                    Stockwire: {{ row.stockwire_venue_name || '' }} #{{ row.stockwire_venue_id }}
                  </q-item-label>
                </q-item-section>
                <q-item-section side>
                  <q-btn
                    flat
                    dense
                    no-caps
                    color="negative"
                    icon="link_off"
                    :label="$q.screen.lt.sm ? undefined : t('stockwire.unlinkVenue')"
                    :aria-label="t('stockwire.unlinkVenue')"
                    data-testid="venue-link-unlink"
                    @click="unlinkVenue(row)"
                  />
                </q-item-section>
              </q-item>
              <q-item v-if="!venueLinks.length">
                <q-item-section class="text-grey-6">
                  {{ t('stockwire.venueLinksEmpty') }}
                </q-item-section>
              </q-item>
            </q-list>
          </q-card>

          <div class="text-subtitle1 q-mt-lg q-mb-sm">
            {{ t('stockwire.categoryMapTitle') }}
          </div>
          <div class="text-caption text-grey-7 q-mb-sm">
            {{ t('stockwire.categoryMapHint') }}
          </div>
          <q-card
            flat
            bordered
            class="q-pa-md"
          >
            <div style="max-width: 620px">
              <q-list
                v-if="$q.screen.lt.sm"
                separator
                class="q-mt-sm"
              >
                <q-card
                  v-for="row in categoryRows"
                  :key="row.idx"
                  flat
                  bordered
                  class="q-ma-xs q-pa-xs"
                >
                  <q-card-section class="q-gutter-xs">
                    <SearchSelect
                      v-model="row.categoryId"
                      :options="stockwireCategories"
                      :label="t('stockwire.category')"
                    />
                    <q-select
                      v-model="row.gearType"
                      :options="gearTypeOptions"
                      dense
                      outlined
                      emit-value
                      map-options
                      :label="t('stockwire.gearType')"
                    />
                  </q-card-section>
                  <q-card-actions align="right">
                    <q-btn
                      dense
                      flat
                      round
                      icon="delete"
                      :aria-label="t('app.actions.delete')"
                      color="negative"
                      @click="categoryRows.splice(row.idx, 1)"
                    />
                  </q-card-actions>
                </q-card>
              </q-list>
              <AdaptiveTable
                v-else
                table-id="settings-stockwire-categories"
                :rows="categoryRows"
                :columns="categoryColumns"
                row-key="idx"
                dense
                hide-bottom
                :no-data-label="t('stockwire.notFound')"
              >
                <template #body-cell-categoryId="cell">
                  <q-td :props="cell">
                    <SearchSelect
                      v-model="cell.row.categoryId"
                      :outlined="false"
                      :options="stockwireCategories"
                      borderless
                      :placeholder="t('stockwire.searchPlaceholder')"
                      :aria-label="t('stockwire.searchPlaceholder')"
                    />
                  </q-td>
                </template>
                <template #body-cell-gearType="cell">
                  <q-td :props="cell">
                    <q-select
                      v-model="cell.row.gearType"
                      :aria-label="cell.col.label"
                      :options="gearTypeOptions"
                      dense
                      borderless
                      emit-value
                      map-options
                    />
                  </q-td>
                </template>
                <template #body-cell-actions="cell">
                  <q-td :props="cell">
                    <q-btn
                      dense
                      flat
                      round
                      size="sm"
                      icon="delete"
                      :aria-label="t('app.actions.delete')"
                      color="negative"
                      @click="categoryRows.splice(cell.row.idx, 1)"
                    />
                  </q-td>
                </template>
              </AdaptiveTable>
              <div class="row q-gutter-sm q-mt-sm">
                <q-btn
                  flat
                  icon="add"
                  :label="t('app.actions.add')"
                  @click="categoryRows.push({ idx: categoryRows.length, categoryId: null, gearType: 'microphone' })"
                />
                <q-btn
                  color="primary"
                  :label="t('stockwire.saveMapping')"
                  :loading="savingMapping"
                  @click="saveMapping"
                />
              </div>
            </div>
          </q-card>
        </q-tab-panel>

        <!-- GDTF SHARE -->
        <q-tab-panel name="gdtf">
          <div class="text-subtitle1 q-mb-sm">
            {{ t('gdtfShare.title') }}
          </div>
          <GdtfShareSettings />
        </q-tab-panel>

        <!-- NETBOX -->
        <q-tab-panel name="netbox">
          <div class="text-subtitle1 q-mb-sm">
            {{ t('settings.netbox.title') }}
          </div>
          <q-card
            flat
            bordered
            class="q-pa-md"
          >
            <div
              class="column q-gutter-md"
              style="max-width: 520px"
            >
              <q-input
                v-model="netboxBaseUrl"
                outlined
                :label="t('settings.netbox.baseUrl')"
                placeholder="http://netbox:8000"
              />
              <q-input
                v-model="netboxPublicUrl"
                outlined
                :label="t('settings.netbox.publicUrl')"
                :hint="t('settings.netbox.publicUrlHint')"
                placeholder="http://host.docker.internal:8010"
              />
              <q-input
                v-model="netboxApiToken"
                outlined
                :label="t('settings.netbox.apiToken')"
                :type="netboxShowToken ? 'text' : 'password'"
                :hint="t('settings.netbox.apiTokenHint')"
                :disable="netboxHasToken && !netboxShowToken"
              />
              <q-input
                v-model="netboxTenantSlug"
                outlined
                :label="t('settings.netbox.tenantSlug')"
                placeholder="stagewire"
              />
              <q-input
                v-model="netboxSiteSlug"
                outlined
                :label="t('settings.netbox.siteSlug')"
                placeholder="hq"
              />
              <q-input
                v-model="netboxDeviceRoleSlug"
                outlined
                :label="t('settings.netbox.deviceRoleSlug')"
                placeholder="stagewire"
              />
              <q-select
                v-model="netboxDeviceStatus"
                outlined
                :options="netboxDeviceStatusOptions"
                emit-value
                map-options
                :label="t('settings.netbox.deviceStatus')"
              />
              <div class="row items-center q-gutter-sm">
                <q-toggle
                  v-model="netboxEnabled"
                  :label="t('settings.netbox.enabled')"
                />
                <q-toggle
                  v-if="netboxHasToken"
                  v-model="netboxShowToken"
                  :label="t('settings.netbox.showToken')"
                />
              </div>
              <div class="row q-gutter-sm items-center">
                <q-btn
                  color="primary"
                  :label="t('app.actions.save')"
                  :loading="savingNetbox"
                  @click="saveNetbox"
                />
                <q-btn
                  outline
                  color="primary"
                  :label="t('settings.netbox.test')"
                  :loading="testingNetbox"
                  @click="testNetbox"
                />
                <q-btn
                  color="positive"
                  icon="sync"
                  :label="t('settings.netbox.provision')"
                  :loading="provisioningNetbox"
                  @click="provisionNetbox"
                />
                <EcStatusChip
                  v-if="netboxTestResult"
                  :icon="netboxTestResult.ok ? 'check' : 'error'"
                  :tone="netboxTestResult.ok ? 'success' : 'danger'"
                >
                  {{ netboxTestResult.ok ? `${netboxTestResult.latency_ms} ms` : netboxTestResult.detail }}
                </EcStatusChip>
                <EcStatusChip
                  v-if="provisionResult"
                  :icon="provisionResult.ok ? 'check' : 'error'"
                  :tone="provisionResult.ok ? 'success' : 'danger'"
                >
                  {{ provisionResultText }}
                </EcStatusChip>
                <EcStatusChip
                  v-if="netboxDeviceTypeId"
                  tone="info"
                >
                  {{ t('settings.netbox.deviceType') }}: #{{ netboxDeviceTypeId }}
                </EcStatusChip>
              </div>
            </div>
          </q-card>
        </q-tab-panel>
      </q-tab-panels>
    </template>
  </q-page>
</template>

<script setup>
import { useConfirm } from '@/composables/useConfirm';
import EcStatusChip from '@sj-tech-sweden/ui/vue/EcStatusChip.vue';
import AppDialog from '@/components/AppDialog.vue';
import EcAsyncBtn from '@sj-tech-sweden/ui/vue/EcAsyncBtn.vue';
import GdtfShareSettings from '@/components/GdtfShareSettings.vue'
import AdaptiveTable from '@/components/AdaptiveTable.vue'
import ChannelTemplatesEditor from '@/components/ChannelTemplatesEditor.vue'
import { computed, onMounted, ref, watch } from 'vue'
import { useQuasar } from 'quasar'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import EcPageHeader from '@sj-tech-sweden/ui/vue/EcPageHeader.vue'
import SearchSelect from '@/components/SearchSelect.vue';
import { api } from '@/boot/api'
import { apiErrorText } from '@/utils/errors'
import { useAuthStore } from '@/stores/auth'
import { useStockwireStore } from '@/stores/stockwire'
import { useNetboxStore } from '@/stores/netbox'
import { SUPPORTED_LOCALES } from '../i18n'
import PasswordField from '@/components/PasswordField.vue'
import CopyField from '@/components/CopyField.vue'

const { t } = useI18n({ useScope: "global" })
const $q = useQuasar()
const confirm = useConfirm();
const authStore = useAuthStore()
const isAdmin = computed(() => authStore.isAdmin)

// "manager" is the stored role; people meet it as "Editor", the word every view-only message uses
// ("Ask an admin for editor access").
const roleOptions = computed(() =>
  ['admin', 'manager', 'viewer'].map((value) => ({ label: t(`settings.users.roleNames.${value}`), value })),
)

const languageOptions = SUPPORTED_LOCALES.map((l) => ({
  label: t(`app.language.${l}`),
  value: l,
}))

/* ---------------- Company ---------------- */
const companyLang = ref('en')
const savingCompany = ref(false)

async function loadCompany() {
  try {
    const { data } = await api.get('/settings/company')
    companyLang.value = data.default_language || 'en'
  } catch {
    /* ignore */
  }
}

async function saveCompany() {
  savingCompany.value = true
  try {
    await api.put('/settings/company', { default_language: companyLang.value })
    localStorage.setItem('sw_company_default_language', companyLang.value)
  } finally {
    savingCompany.value = false
  }
}

/* ---------------- Stockwire integration ---------------- */
const stockwire = useStockwireStore()
const stockwireBaseUrl = ref('')
const stockwireApiKey = ref('')
const stockwireEnabled = ref(false)
const stockwireHasKey = ref(false)
const stockwireShowKey = ref(false)
const savingStockwire = ref(false)
const testingStockwire = ref(false)
const testResult = ref(null)
const stockwirePublicUrl = ref('')
const connectingRental = ref(false)
const connectResult = ref(null)
const connectResultText = computed(() => {
  const r = connectResult.value;
  if (!r) return '';
  if (!r.code) return r.message || '';
  return t(`stockwire.connect.${r.code}`, { detail: r.message || '' });
});

async function loadStockwire() {
  try {
    const { data } = await api.get('/settings/stockwire')
    stockwireBaseUrl.value = data.base_url || ''
    stockwirePublicUrl.value = data.public_url || ''
    stockwireEnabled.value = !!data.enabled
    stockwireHasKey.value = !!data.has_api_key
    stockwireApiKey.value = ''
    stockwireShowKey.value = false
  } catch {
    /* ignore */
  }
  loadVenueLinks()
}

const venueLinks = ref([])
async function loadVenueLinks() {
  try {
    venueLinks.value = await stockwire.venueLinks()
  } catch {
    venueLinks.value = []
  }
}
async function unlinkVenue(row) {
  try {
    await stockwire.unlinkVenue(row.venue_id)
    venueLinks.value = venueLinks.value.filter((r) => r.venue_id !== row.venue_id)
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) || String(err) })
  }
}

async function saveStockwire() {
  savingStockwire.value = true
  try {
    await api.put('/settings/stockwire', {
      enabled: stockwireEnabled.value,
      base_url: stockwireBaseUrl.value,
      public_url: stockwirePublicUrl.value,
      api_key: stockwireApiKey.value || null,
    })
    // Keep the global integration flag in sync so every dependent component reacts immediately
    // (the Settings tab itself stays visible so the integration can be re-enabled).
    stockwire.integration = { ...stockwire.integration, enabled: stockwireEnabled.value }
    if (stockwireApiKey.value) stockwireHasKey.value = true
    stockwireApiKey.value = ''
    stockwireShowKey.value = false
  } finally {
    savingStockwire.value = false
  }
}

async function connectRental() {
  connectingRental.value = true
  connectResult.value = null
  try {
    await saveStockwire()
    const { data } = await api.post('/settings/stockwire/connect-rental')
    connectResult.value = data
  } catch (e) {
    connectResult.value = {
      ok: false,
      message: e?.response?.data?.detail || t('stockwire.connectFailed'),
    }
  } finally {
    connectingRental.value = false
  }
}

async function testStockwire() {
  testingStockwire.value = true
  testResult.value = null
  try {
    const { data } = await api.post('/settings/stockwire/test')
    testResult.value = data
  } catch (e) {
    testResult.value = {
      ok: false,
      detail:
        e?.response?.data?.detail || t('settings.stockwire.notConfigured'),
    }
  } finally {
    testingStockwire.value = false
  }
}

/* ---------------- NetBox integration ---------------- */
const netbox = useNetboxStore()
const netboxBaseUrl = ref('')
const netboxPublicUrl = ref('')
const netboxApiToken = ref('')
const netboxHasToken = ref(false)
const netboxShowToken = ref(false)
const netboxTenantSlug = ref('')
const netboxSiteSlug = ref('')
const netboxDeviceRoleSlug = ref('stagewire')
const netboxDeviceStatus = ref('staged')
const netboxDeviceTypeId = ref(null)
const netboxEnabled = ref(false)
const savingNetbox = ref(false)
const testingNetbox = ref(false)
const netboxTestResult = ref(null)
const provisioningNetbox = ref(false)
const provisionResult = ref(null)
const netboxDeviceStatusOptions = computed(() =>
  ['active', 'planned', 'staged', 'offline', 'deprecated', 'inventory'].map((value) => ({
    label: t(`settings.netbox.deviceStatusNames.${value}`),
    value,
  })),
)

const provisionResultText = computed(() => {
  const r = provisionResult.value
  if (!r) return ''
  if (!r.ok) return t('settings.netbox.provisionFailed', { detail: r.message })
  if (r.code === 'partial') return t('settings.netbox.provisionPartial')
  return t('settings.netbox.provisioned')
})

async function loadNetbox() {
  try {
    const { data } = await api.get('/netbox')
    netboxBaseUrl.value = data.base_url || ''
    netboxPublicUrl.value = data.public_url || ''
    netboxTenantSlug.value = data.tenant_slug || ''
    netboxSiteSlug.value = data.site_slug || ''
    netboxDeviceRoleSlug.value = data.device_role_slug || 'stagewire'
    netboxDeviceStatus.value = data.default_device_status || 'staged'
    netboxDeviceTypeId.value = data.device_type_id || null
    netboxEnabled.value = !!data.enabled
    netboxHasToken.value = !!data.has_api_token
    netboxApiToken.value = ''
    netboxShowToken.value = false
  } catch {
    /* ignore */
  }
}

async function saveNetbox() {
  savingNetbox.value = true
  try {
    await api.put('/netbox', {
      enabled: netboxEnabled.value,
      base_url: netboxBaseUrl.value,
      public_url: netboxPublicUrl.value,
      api_token: netboxApiToken.value || null,
      tenant_slug: netboxTenantSlug.value,
      site_slug: netboxSiteSlug.value,
      device_role_slug: netboxDeviceRoleSlug.value,
      default_device_status: netboxDeviceStatus.value,
    })
    netbox.integration = { ...netbox.integration, enabled: netboxEnabled.value }
    if (netboxApiToken.value) netboxHasToken.value = true
    netboxApiToken.value = ''
    netboxShowToken.value = false
  } finally {
    savingNetbox.value = false
  }
}

async function testNetbox() {
  testingNetbox.value = true
  netboxTestResult.value = null
  try {
    const { data } = await api.post('/netbox/test')
    netboxTestResult.value = data
  } catch (e) {
    testResult.value = {
      ok: false,
      detail:
        e?.response?.data?.detail || t('settings.netbox.notConfigured'),
    }
  } finally {
    testingNetbox.value = false
  }
}

async function provisionNetbox() {
  provisioningNetbox.value = true
  provisionResult.value = null
  try {
    await saveNetbox()
    const { data } = await api.post('/netbox/provision')
    provisionResult.value = data
    if (data?.ok) await loadNetbox()
  } catch (e) {
    provisionResult.value = {
      ok: false,
      message: e?.response?.data?.detail || 'provision_failed',
    }
  } finally {
    provisioningNetbox.value = false
  }
}

/* ---------------- Stockwire category mapping ---------------- */
const categoryRows = ref([])
const stockwireCategories = ref([])
const savingMapping = ref(false)
const gearTypeOptions = [
  { label: t('stockwire.selectMixer'), value: 'mixer' },
  { label: t('stockwire.selectSource'), value: 'microphone' },
  { label: t('stockwire.gearTypeNames.di'), value: 'di' },
  { label: t('stockwire.gearTypeNames.wireless'), value: 'wireless' },
  { label: t('stockwire.gearTypeNames.stagebox'), value: 'stagebox' },
  { label: t('stockwire.selectStand'), value: 'stand' },
  { label: t('stockwire.gearTypeNames.speaker'), value: 'speaker' },
  { label: t('stockwire.gearTypeNames.monitor'), value: 'monitor' },
  { label: t('stockwire.gearTypeNames.other'), value: 'other' },
]
const categoryColumns = [
  { name: 'categoryId', label: t('stockwire.category'), field: 'categoryId', align: 'left', min: 220, width: 320, grow: 3, required: true },
  { name: 'gearType', label: t('stockwire.gearType'), field: 'gearType', align: 'left', min: 160, width: 200, grow: 0 },
  { name: 'actions', label: '', field: 'actions', align: 'right', min: 56, width: 56, grow: 0 },
]

async function loadCategoryMap() {
  try {
    const [{ data: mapData }, { data: catData }] = await Promise.all([
      api.get('/settings/stockwire/category-map'),
      api.get('/stockwire/categories'),
    ])
    stockwireCategories.value = (catData.categories || []).map((c) => ({ value: c.id, label: c.path }))
    const mapping = mapData.mapping || {}
    categoryRows.value = Object.entries(mapping).map(([categoryId, gearType], idx) => ({
      idx,
      categoryId: Number(categoryId),
      gearType,
    }))
  } catch {
    /* ignore */
  }
}

async function saveMapping() {
  savingMapping.value = true
  try {
    const mapping = {}
    for (const row of categoryRows.value) {
      if (row.categoryId && row.gearType) mapping[String(row.categoryId)] = row.gearType
    }
    await api.put('/settings/stockwire/category-map', { mapping })
  } finally {
    savingMapping.value = false
  }
}

const router = useRouter()
const tab = ref('users')

/* ---------------- Users ---------------- */
const users = ref([])
const usersLoading = ref(false)
const userDialog = ref(false)
const editingUser = ref(null)
const savingUser = ref(false)
const userForm = ref(blankUser())

function blankUser() {
  return {
    email: '',
    password: '',
    first_name: '',
    last_name: '',
    role: 'viewer',
    is_active: true,
    preferred_language: 'en',
  }
}

// A user made with only a full name (the first admin, an SSO or API-made account) has no first and
// last name, so the full name comes first. The phone cards and the table show the same.
const userName = (u) => (u.full_name || `${u.first_name || ''} ${u.last_name || ''}`).trim();
const roleName = (value) => (value ? t(`settings.users.roleNames.${value}`, value) : '');

const userColumns = [
  { name: 'email', label: t('settings.users.email'), field: 'email', align: 'left', min: 200, width: 260, grow: 2, required: true },
  { name: 'name', label: t('settings.users.name'), field: userName, align: 'left', min: 140, width: 200, grow: 2 },
  {
    name: 'role',
    label: t('settings.users.role'),
    field: 'role',
    format: roleName,
    align: 'left',
    min: 90,
    width: 120,
    grow: 0,
  },
  { name: 'active', label: t('settings.users.active'), field: 'is_active', align: 'left', min: 90, width: 120, grow: 0 },
  { name: 'actions', label: '', field: 'actions', align: 'right', min: 96, width: 120, grow: 0 },
]

async function loadUsers() {
  usersLoading.value = true
  try {
    const { data } = await api.get('/auth/users')
    users.value = data
  } catch {
    /* ignore */
  } finally {
    usersLoading.value = false
  }
}

function openCreateUser() {
  editingUser.value = null
  userForm.value = blankUser()
  userDialog.value = true
}

function openEditUser(row) {
  editingUser.value = row.id
  userForm.value = {
    email: row.email,
    password: '',
    first_name: row.first_name,
    last_name: row.last_name,
    role: row.role,
    is_active: row.is_active,
    preferred_language: row.preferred_language || 'en',
  }
  userDialog.value = true
}

async function saveUser() {
  savingUser.value = true
  try {
    const payload = { ...userForm.value }
    if (!payload.password) delete payload.password
    if (editingUser.value) {
      await api.put(`/auth/users/${editingUser.value}`, payload)
    } else {
      await api.post('/auth/users', payload)
    }
    userDialog.value = false
    await loadUsers()
  } catch (err) {
    // e.g. a password shorter than the server's minimum: say why instead of nothing happening
    $q.notify({ type: 'negative', message: apiErrorText(err, t('settings.users.failed')) })
  } finally {
    savingUser.value = false
  }
}

/* ---- Invite and password reset links (no email: the admin copies the link) ---- */
const pendingLinks = ref([])
const inviteDialog = ref(false)
const inviteForm = ref({ email: '', role: 'viewer' })
const linkDialog = ref(false)
const madeLink = ref(null)
const makingLink = ref(false)

// SSO accounts set their password at the identity provider, so they get no reset link.
const isLocalUser = (u) => !['oidc', 'saml'].includes(String(u.auth_source || 'local').toLowerCase())

const formatWhen = (iso) => (iso ? new Date(iso).toLocaleString() : '')

async function loadLinks() {
  try {
    const { data } = await api.get('/auth/invites')
    pendingLinks.value = data
  } catch {
    pendingLinks.value = []
  }
}

function showLink(data) {
  // The router runs in history mode, so the link is the app's own origin plus the route.
  const url = new URL(router.resolve(`/invite/${data.token}`).href, window.location.origin).href
  madeLink.value = { ...data, url }
  linkDialog.value = true
}

function openInvite() {
  inviteForm.value = { email: '', role: 'viewer' }
  inviteDialog.value = true
}

async function makeInvite() {
  makingLink.value = true
  try {
    const { data } = await api.post('/auth/invites', inviteForm.value)
    inviteDialog.value = false
    showLink(data)
    await loadLinks()
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) })
  } finally {
    makingLink.value = false
  }
}

async function makeResetLink(row) {
  try {
    const { data } = await api.post(`/auth/users/${row.id}/reset-link`)
    showLink(data)
    await loadLinks()
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) })
  }
}

async function revokeLink(row) {
  try {
    await api.delete(`/auth/invites/${row.id}`)
  } catch (err) {
    $q.notify({ type: 'negative', message: apiErrorText(err) })
  }
  await loadLinks()
}

// A Quasar dialog like the rest of the app (it was the browser's own confirm(), which looks foreign
// and is blocked in some embedded browsers), and a failure says why instead of nothing happening.
function deleteUser(row) {
  confirm({
    title: t('common.delete'),
    message: t('settings.users.deleteConfirm', { email: row.email }),
    danger: true,
    'data-testid': 'user-delete-confirm',
  }).onOk(async () => {
    try {
      await api.delete(`/auth/users/${row.id}`)
      $q.notify({ type: 'positive', message: t('settings.users.deleted') })
    } catch (err) {
      $q.notify({ type: 'negative', message: apiErrorText(err, t('common.deleteFailed')) })
    }
    await loadUsers()
  })
}

/* ---------------- SSO ---------------- */
const ssoConfig = ref(null)
const ssoLoading = ref(false)
const savingSso = ref(false)
const providerDialog = ref(false)
const providerType = ref('oidc')
const editingProviderIndex = ref(null)
const providerForm = ref(blankProvider())

function blankProvider() {
  return {
    key: '',
    display_name: '',
    enabled: true,
    allow_auto_create: false,
    issuer: '',
    authorization_endpoint: '',
    token_endpoint: '',
    jwks_uri: '',
    client_id: '',
    client_secret: '',
    scopes: 'openid email profile',
    group_claim: 'groups',
    email_claim: 'email',
    name_claim: 'name',
    subject_claim: 'sub',
    idp_entity_id: '',
    idp_sso_url: '',
    idp_x509_cert: '',
    sp_entity_id: '',
    acs_url: '',
    group_attribute: 'groups',
    email_attribute: 'email',
    name_attribute: 'name',
    subject_attribute: 'nameID',
  }
}

const groupMappings = ref([])

watch(
  () => ssoConfig.value?.group_role_map,
  (map) => {
    groupMappings.value = Object.entries(map || {}).map(([group, role]) => ({ group, role }))
  },
  { immediate: true },
)

async function loadSso() {
  ssoLoading.value = true
  try {
    const { data } = await api.get('/auth/sso/config')
    ssoConfig.value = data
  } catch {
    /* ignore */
  } finally {
    ssoLoading.value = false
  }
}

function openProvider(type, index = null) {
  providerType.value = type
  editingProviderIndex.value = index
  if (index === null) {
    providerForm.value = blankProvider()
  } else {
    const list = type === 'oidc' ? ssoConfig.value.oidc_providers : ssoConfig.value.saml_providers
    providerForm.value = { ...list[index] }
  }
  providerDialog.value = true
}

function saveProvider() {
  const list = providerType.value === 'oidc' ? ssoConfig.value.oidc_providers : ssoConfig.value.saml_providers
  const clean = { ...providerForm.value }
  if (editingProviderIndex.value === null) {
    list.push(clean)
  } else {
    list[editingProviderIndex.value] = clean
  }
  providerDialog.value = false
}

async function saveSso() {
  savingSso.value = true
  try {
    const mapped = {}
    for (const row of groupMappings.value) {
      if (row.group && row.role) mapped[row.group] = row.role
    }
    ssoConfig.value.group_role_map = mapped
    await api.put('/auth/sso/config', ssoConfig.value)
    await loadSso()
  } finally {
    savingSso.value = false
  }
}

onMounted(() => {
  if (isAdmin.value) {
    loadUsers()
    loadLinks()
    loadSso()
    loadCompany()
    loadStockwire()
    loadCategoryMap()
    loadNetbox()
  }
})

watch(isAdmin, (v) => {
  if (v) {
    loadUsers()
    loadLinks()
    loadSso()
    loadCompany()
    loadStockwire()
    loadCategoryMap()
    loadNetbox()
  }
})
</script>
