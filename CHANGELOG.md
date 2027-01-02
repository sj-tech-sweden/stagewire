# Changelog

## [1.30.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.29.0...stagewire-v1.30.0) (2027-01-02)


### Features

* **auth:** see and sign out signed-in devices; limit device codes per address ([fd0f727](https://github.com/sj-tech-sweden/stagewire/commit/fd0f727d1fc3eabcf70681d1c0220f432153be33))
* **auth:** see and sign out signed-in devices; limit device codes per address ([d0096c6](https://github.com/sj-tech-sweden/stagewire/commit/d0096c61cf9009bca8a8394b6a592f726ec99a69))


### Bug Fixes

* **api:** read no request body past a limit, also before sign-in ([1a15061](https://github.com/sj-tech-sweden/stagewire/commit/1a1506124aaa5e1daf2c41c5e5db04a4a86a4f2f))
* **api:** read no request body past a limit, also before sign-in ([b57ab92](https://github.com/sj-tech-sweden/stagewire/commit/b57ab92e76d7b62c686341e2327779a216ce4848))
* **auth:** run the session devices migration after the schema drift migration ([#505](https://github.com/sj-tech-sweden/stagewire/issues/505)) ([4a8ed41](https://github.com/sj-tech-sweden/stagewire/commit/4a8ed41c224ad376dcd63204a688243e5d715695))
* DMX universes in range, one key per new row in console sync, schema matches models ([d8c3323](https://github.com/sj-tech-sweden/stagewire/commit/d8c3323481989c451d24008d25526dae11d89949))
* DMX universes in range, one key per new row in console sync, schema matches models ([d47d0b6](https://github.com/sj-tech-sweden/stagewire/commit/d47d0b6bce22d858f10668a89a5867e74d48301d))
* **labels:** keep a saved label design small and one level deep ([556f9c1](https://github.com/sj-tech-sweden/stagewire/commit/556f9c1d08ae2139b2c208746c3a02199158abcc))
* **labels:** keep a saved label design small and one level deep ([53541e0](https://github.com/sj-tech-sweden/stagewire/commit/53541e03db5872d34b2ab404f4d829fe9c2ecb5e))
* **lighting:** a corrected channel count reaches the fixtures patched with the mode ([ae197d0](https://github.com/sj-tech-sweden/stagewire/commit/ae197d0c2499b1e36b8ad2b1f9e2ac537c032218))
* **lighting:** a corrected channel count reaches the fixtures patched with the mode ([811c936](https://github.com/sj-tech-sweden/stagewire/commit/811c93601db0d01617649f77b1b52ee8009af47a))
* names in the users list, lint the api scripts too ([eb105b2](https://github.com/sj-tech-sweden/stagewire/commit/eb105b2304a1aee2840ad9fc40e25c45fca30259))
* names in the users list, lint the api scripts too ([ddcb055](https://github.com/sj-tech-sweden/stagewire/commit/ddcb05526df6f2bbb2198c4ee6b6e76d1ea08368))
* **video:** show what decks and encoders do, and how long they can record ([#506](https://github.com/sj-tech-sweden/stagewire/issues/506)) ([66661e0](https://github.com/sj-tech-sweden/stagewire/commit/66661e02d0875dd869609c68a7f2e8d7877f3e41))
* **web:** use ui 0.12.1 so page headers fit on a phone ([#507](https://github.com/sj-tech-sweden/stagewire/issues/507)) ([8a7d6fc](https://github.com/sj-tech-sweden/stagewire/commit/8a7d6fcad25a5066fd80ddb7823fc115df70df1e))


### Other

* **deps:** update dependency dompurify to v3.5.3 ([#508](https://github.com/sj-tech-sweden/stagewire/issues/508)) ([edd9b1d](https://github.com/sj-tech-sweden/stagewire/commit/edd9b1db270e3b19467fe0d275c1702d8abacaa3))
* **deps:** update dependency pillow to v13.1.0 [security] ([#511](https://github.com/sj-tech-sweden/stagewire/issues/511)) ([8971209](https://github.com/sj-tech-sweden/stagewire/commit/8971209e28c453d4861ebd5f6a4ab9547785436f))
* **deps:** update dependency vue to v3.5.49 ([#509](https://github.com/sj-tech-sweden/stagewire/issues/509)) ([0e07806](https://github.com/sj-tech-sweden/stagewire/commit/0e078063c089e9ddf8516adca3c0954c7c727d8b))
* **deps:** update dependency vue-i18n to v11.7.4 ([#510](https://github.com/sj-tech-sweden/stagewire/issues/510)) ([cdaa6ce](https://github.com/sj-tech-sweden/stagewire/commit/cdaa6ce5be86ec5aa81cb345e4fec0996c958cf2))

## [1.29.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.28.0...stagewire-v1.29.0) (2026-12-30)


### Features

* **lighting:** fill in 3D layouts that Stagewire knows when live light starts ([#496](https://github.com/sj-tech-sweden/stagewire/issues/496)) ([d0951e4](https://github.com/sj-tech-sweden/stagewire/commit/d0951e4b2c848c2bbf92a90bfea6ab8fd484bf91))
* **lighting:** Stagewire Console can send its changes to the rig back to the job ([#495](https://github.com/sj-tech-sweden/stagewire/issues/495)) ([23583d0](https://github.com/sj-tech-sweden/stagewire/commit/23583d0edac30a7a597e013fe36fa8d6fdb58f28))

## [1.28.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.27.0...stagewire-v1.28.0) (2026-12-30)


### Features

* **3d:** choose the colour of an item's cloth or lacquer ([#484](https://github.com/sj-tech-sweden/stagewire/issues/484)) ([43ad07a](https://github.com/sj-tech-sweden/stagewire/commit/43ad07a6406a4abecc6fadbdba6333db8bac9574))
* **3d:** draw everything on the plan as a 3D model when there is one ([#479](https://github.com/sj-tech-sweden/stagewire/issues/479)) ([5111943](https://github.com/sj-tech-sweden/stagewire/commit/511194384c8b7a5f4adeb5d261f8f8d9ccda795c))
* **labels:** make your own labels, and print with the shared package ([#478](https://github.com/sj-tech-sweden/stagewire/issues/478)) ([9583107](https://github.com/sj-tech-sweden/stagewire/commit/95831072e908a7ef96b9780cbfe9694e63f4da4b))
* **lighting:** connect Stagewire Console with a code and light the 3D view from it ([#489](https://github.com/sj-tech-sweden/stagewire/issues/489)) ([ff76d75](https://github.com/sj-tech-sweden/stagewire/commit/ff76d75e63e0ca1b5b3072818d612191026c3808))
* **lighting:** keep fixtures made in Stagewire Console for use in every job ([#490](https://github.com/sj-tech-sweden/stagewire/issues/490)) ([16912ca](https://github.com/sj-tech-sweden/stagewire/commit/16912ca6b99087fc547988cca606ebd3f0c7f6a4))
* **web:** draw every Stockwire product with its 3D model ([#477](https://github.com/sj-tech-sweden/stagewire/issues/477)) ([2ffe907](https://github.com/sj-tech-sweden/stagewire/commit/2ffe907125b8eb5e82f9497d3aaafdff1443fea8))


### Bug Fixes

* **deps:** update dependency @sj-tech-sweden/3d-models to ^0.5.0 ([#476](https://github.com/sj-tech-sweden/stagewire/issues/476)) ([18b4e43](https://github.com/sj-tech-sweden/stagewire/commit/18b4e43dfabb8c0c2fb031a5c9f44e0648667e45))
* **deps:** update frontend dependencies ([#483](https://github.com/sj-tech-sweden/stagewire/issues/483)) ([0f9166f](https://github.com/sj-tech-sweden/stagewire/commit/0f9166fedbd75a37412f9d5a4e1624cf3bdc5e64))
* **labels:** join the two last database migrations ([#491](https://github.com/sj-tech-sweden/stagewire/issues/491)) ([3d26836](https://github.com/sj-tech-sweden/stagewire/commit/3d26836edce4103ae8bca780c7c57496bfcac5f7))
* **lighting:** a corrected weight and power come along when an own fixture is used again ([#493](https://github.com/sj-tech-sweden/stagewire/issues/493)) ([33408c2](https://github.com/sj-tech-sweden/stagewire/commit/33408c2dd15c0c3433cb2a95e0b735463137576d))


### Other

* **3d:** take the plan's models and heights from the shared package ([#480](https://github.com/sj-tech-sweden/stagewire/issues/480)) ([7bba3ad](https://github.com/sj-tech-sweden/stagewire/commit/7bba3ade3f09957f08369f76ca2a03e0d1a72178))
* **deps:** lock file maintenance ([#481](https://github.com/sj-tech-sweden/stagewire/issues/481)) ([cef59ed](https://github.com/sj-tech-sweden/stagewire/commit/cef59edeaeaa60b8d8dde6001e10a7bd4bcf4a49))
* **deps:** lock file maintenance ([#482](https://github.com/sj-tech-sweden/stagewire/issues/482)) ([c08622a](https://github.com/sj-tech-sweden/stagewire/commit/c08622a7fc21f3e91dba96af34e8e64a57fa4903))
* **deps:** lock file maintenance ([#485](https://github.com/sj-tech-sweden/stagewire/issues/485)) ([6915026](https://github.com/sj-tech-sweden/stagewire/commit/6915026bd415dd498db35bf184ea7bacd92ac853))
* **deps:** lock file maintenance ([#486](https://github.com/sj-tech-sweden/stagewire/issues/486)) ([04f58ee](https://github.com/sj-tech-sweden/stagewire/commit/04f58ee57c0722d4613d71993e43e0091a6c80f6))
* **deps:** update dependency marked to v18.4.5 ([#488](https://github.com/sj-tech-sweden/stagewire/issues/488)) ([95d090d](https://github.com/sj-tech-sweden/stagewire/commit/95d090d4a24e328e487fd1bf3c88bc760baaeb8f))
* **deps:** update dependency vue-i18n to v11.7.3 ([#492](https://github.com/sj-tech-sweden/stagewire/issues/492)) ([b608444](https://github.com/sj-tech-sweden/stagewire/commit/b60844457e6638c63ad5f2cb0446a77c7d58cf6b))
* screenshots for the 1.27.0 release highlights ([#473](https://github.com/sj-tech-sweden/stagewire/issues/473)) ([6af40eb](https://github.com/sj-tech-sweden/stagewire/commit/6af40eb4c54281327ea1bb07090a045d45e4990e))
* screenshots for the 1.28.0 release highlights ([#494](https://github.com/sj-tech-sweden/stagewire/issues/494)) ([64d09c8](https://github.com/sj-tech-sweden/stagewire/commit/64d09c8a395c1ace8eef47402fc1fc40160c94cc))
* **ui:** use the shared side panel and status labels in search lists ([#475](https://github.com/sj-tech-sweden/stagewire/issues/475)) ([62b02b2](https://github.com/sj-tech-sweden/stagewire/commit/62b02b2b36a125dc90bf5a5d2049fc49fe03ebf6))

## [1.27.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.26.0...stagewire-v1.27.0) (2026-12-26)


### Features

* **auth:** invite and password reset links, server-side password minimum ([#432](https://github.com/sj-tech-sweden/stagewire/issues/432)) ([0708d1e](https://github.com/sj-tech-sweden/stagewire/commit/0708d1e9d6a8a82351f1ac7f9bbb006c887f6cbf))
* draw gear as its Stockwire 3D model in the 3D view ([#418](https://github.com/sj-tech-sweden/stagewire/issues/418)) ([7d94e57](https://github.com/sj-tech-sweden/stagewire/commit/7d94e578d4b18b4516088fa1933408cfa67cd2b8))
* draw rigging on the stage plot ([#383](https://github.com/sj-tech-sweden/stagewire/issues/383)) ([3a7c5ea](https://github.com/sj-tech-sweden/stagewire/commit/3a7c5ea3ef2a0116e3cbdde98699e52952cfa51e))
* draw rigging on the stage plot ([#383](https://github.com/sj-tech-sweden/stagewire/issues/383)) ([bf43051](https://github.com/sj-tech-sweden/stagewire/commit/bf43051c3503f98180d92ebeac4c1aaafaaa4dc4))
* draw the power tree on the stage plot ([#382](https://github.com/sj-tech-sweden/stagewire/issues/382)) ([#421](https://github.com/sj-tech-sweden/stagewire/issues/421)) ([acc68a9](https://github.com/sj-tech-sweden/stagewire/commit/acc68a9e512aae318b77803496580f35afe36f12))
* **jobs:** deleted jobs go to a trash, restorable for 30 days ([#435](https://github.com/sj-tech-sweden/stagewire/issues/435)) ([0f83a33](https://github.com/sj-tech-sweden/stagewire/commit/0f83a337b648dc352a1a880275d358daafbde286))
* **lighting:** flash a fixture by tapping it on the stage plot ([#422](https://github.com/sj-tech-sweden/stagewire/issues/422)) ([32d6dd4](https://github.com/sj-tech-sweden/stagewire/commit/32d6dd4ed0df3b38581412b39a6481666300e348))
* **lighting:** GDTF Share with the organisation's own login, aim at a spot, review fixes ([#458](https://github.com/sj-tech-sweden/stagewire/issues/458)) ([a7eff3d](https://github.com/sj-tech-sweden/stagewire/commit/a7eff3d4fa04a916a839f1357e8279c777675b64))
* **lighting:** identify a fixture by flashing it through Link ([#397](https://github.com/sj-tech-sweden/stagewire/issues/397)) ([#419](https://github.com/sj-tech-sweden/stagewire/issues/419)) ([aa9ed62](https://github.com/sj-tech-sweden/stagewire/commit/aa9ed624c00ab988e7f996cf8afba9c63f4fda2d))
* **lighting:** lamp check with faults sent to Stockwire ([#398](https://github.com/sj-tech-sweden/stagewire/issues/398), part 1) ([5450246](https://github.com/sj-tech-sweden/stagewire/commit/54502465671c7f691b84d2955df9734622a026ca))
* **lighting:** lamp check with faults sent to Stockwire ([#398](https://github.com/sj-tech-sweden/stagewire/issues/398)) ([390c38e](https://github.com/sj-tech-sweden/stagewire/commit/390c38ef5b66741eafdbfcc741e39649ee730be0))
* **lighting:** live light in the 3D view from Art-Net/sACN via Link ([#454](https://github.com/sj-tech-sweden/stagewire/issues/454)) ([8703f66](https://github.com/sj-tech-sweden/stagewire/commit/8703f6657134307ba9e454e1888739507b6ca26f))
* **lighting:** set one RDM device's DMX address from the RDM check ([#395](https://github.com/sj-tech-sweden/stagewire/issues/395)) ([#414](https://github.com/sj-tech-sweden/stagewire/issues/414)) ([ba4146c](https://github.com/sj-tech-sweden/stagewire/commit/ba4146ca2a61b36dd936ee36f61006ad54bb537d))
* **link:** lamp and device hours and status messages over RDM ([#398](https://github.com/sj-tech-sweden/stagewire/issues/398)) ([8562db8](https://github.com/sj-tech-sweden/stagewire/commit/8562db83d4bdfc7f3a66f94b18e146b7ea4309d0))
* **link:** lamp and device hours over RDM for the lamp check ([#398](https://github.com/sj-tech-sweden/stagewire/issues/398), part 2) ([6cf7d8d](https://github.com/sj-tech-sweden/stagewire/commit/6cf7d8d09298ded9a1e7d510814d027aff263802))
* **link:** Link says when a newer Link is out ([#440](https://github.com/sj-tech-sweden/stagewire/issues/440)) ([cb09224](https://github.com/sj-tech-sweden/stagewire/commit/cb09224d8dc96addb18332803c263633733a2d65))
* **link:** live DMX monitor through Link ([#399](https://github.com/sj-tech-sweden/stagewire/issues/399)) ([45de58b](https://github.com/sj-tech-sweden/stagewire/commit/45de58b4cc8c84b910e9e784bfdddd55029ff35d))
* **link:** live DMX monitor through Link ([#399](https://github.com/sj-tech-sweden/stagewire/issues/399)) ([4c74467](https://github.com/sj-tech-sweden/stagewire/commit/4c74467601471a80f6c6b0d668c7cb44e5a94172))
* read jobs offline on show day ([#380](https://github.com/sj-tech-sweden/stagewire/issues/380)) ([#416](https://github.com/sj-tech-sweden/stagewire/issues/416)) ([344d98b](https://github.com/sj-tech-sweden/stagewire/commit/344d98baa6edf7281f6e315b63a37a21e906f465))
* ready-for-show page ([#379](https://github.com/sj-tech-sweden/stagewire/issues/379)) ([#412](https://github.com/sj-tech-sweden/stagewire/issues/412)) ([cf2dc94](https://github.com/sj-tech-sweden/stagewire/commit/cf2dc948ef3bb2674b7111692ae579ba8541ba61))
* **share:** list and revoke crew share links ([#437](https://github.com/sj-tech-sweden/stagewire/issues/437)) ([8180d23](https://github.com/sj-tech-sweden/stagewire/commit/8180d2341f27ace862323be55fee19be5141281b))
* smoother live light and 3D detail that follows the device (Link protocol 41) ([#471](https://github.com/sj-tech-sweden/stagewire/issues/471)) ([5cef7d3](https://github.com/sj-tech-sweden/stagewire/commit/5cef7d3bcd8337c2f3e09ece198ef0a59d154dc7))
* start a new job from an earlier job ([#381](https://github.com/sj-tech-sweden/stagewire/issues/381)) ([#420](https://github.com/sj-tech-sweden/stagewire/issues/420)) ([5a1044d](https://github.com/sj-tech-sweden/stagewire/commit/5a1044d3d6d35b589382d4ee0ca80401e1788ed2))
* Stockwire 3D models in the 3D view ([#418](https://github.com/sj-tech-sweden/stagewire/issues/418)) ([2800873](https://github.com/sj-tech-sweden/stagewire/commit/28008739e24df4f6780ee63779bf08d4f0e1416e))
* **stockwire:** tell stockwire-rental which venues are linked ([#459](https://github.com/sj-tech-sweden/stagewire/issues/459)) ([5c7438e](https://github.com/sj-tech-sweden/stagewire/commit/5c7438e3f217547d877e2c1cd9b391fcffe04678))
* **ui:** use the shared base look, side menu, table, scanner and undo buttons ([#455](https://github.com/sj-tech-sweden/stagewire/issues/455)) ([65ac7bf](https://github.com/sj-tech-sweden/stagewire/commit/65ac7bf7ad84e7647f0476087c37247dfbd226e8))
* **ui:** use the shared date and colour fields ([#451](https://github.com/sj-tech-sweden/stagewire/issues/451)) ([0823842](https://github.com/sj-tech-sweden/stagewire/commit/082384298420435ed7ad0f48bff48d4143cce17a))
* **ui:** use the shared header, login card and page header ([#449](https://github.com/sj-tech-sweden/stagewire/issues/449)) ([b3608e4](https://github.com/sj-tech-sweden/stagewire/commit/b3608e40e568eaead3870ffc03e82b4001fc9d13))
* **ui:** use the shared number field ([#453](https://github.com/sj-tech-sweden/stagewire/issues/453)) ([9ed4013](https://github.com/sj-tech-sweden/stagewire/commit/9ed4013b824a6803ce41c54c68f2d713968eae30))
* **web:** strict Content-Security-Policy ([#441](https://github.com/sj-tech-sweden/stagewire/issues/441)) ([2edc3b4](https://github.com/sj-tech-sweden/stagewire/commit/2edc3b426b42dd626d66c2ccd997bf2f466e8649))
* **web:** use the new font and shared colours instead of teal ([#466](https://github.com/sj-tech-sweden/stagewire/issues/466)) ([d470109](https://github.com/sj-tech-sweden/stagewire/commit/d4701096f01f54cbeec8ea52cf0ff44f485c65c3))
* **web:** use the shared full-size dialogs, questions and copy fields ([#463](https://github.com/sj-tech-sweden/stagewire/issues/463)) ([146e95e](https://github.com/sj-tech-sweden/stagewire/commit/146e95e54af494cfc16ff8ef437ca603a1f531ec))
* **web:** use the shared light mode ([#447](https://github.com/sj-tech-sweden/stagewire/issues/447)) ([6f26dee](https://github.com/sj-tech-sweden/stagewire/commit/6f26dee652b012c8152bfcc971196e309ca36121))


### Bug Fixes

* 1.27.0 review fixes (fast strobes, live DMX room, monitor stop, viewers watch) ([#472](https://github.com/sj-tech-sweden/stagewire/issues/472)) ([839165d](https://github.com/sj-tech-sweden/stagewire/commit/839165d1acdb07046cc83684c6f54a09365eaf85))
* **deps:** update dependency @sj-tech-sweden/ui to ^0.10.0 ([#467](https://github.com/sj-tech-sweden/stagewire/issues/467)) ([ec59821](https://github.com/sj-tech-sweden/stagewire/commit/ec5982105744e6791762c811085cebe8f022558c))
* **deps:** update dependency @sj-tech-sweden/ui to ^0.6.0 ([#457](https://github.com/sj-tech-sweden/stagewire/issues/457)) ([4c2a6bb](https://github.com/sj-tech-sweden/stagewire/commit/4c2a6bb406d85883355c15afce1dfc1ab004ef7a))
* **deps:** update dependency three to v0.188.0 ([#411](https://github.com/sj-tech-sweden/stagewire/issues/411)) ([75956a8](https://github.com/sj-tech-sweden/stagewire/commit/75956a8352b692cfdea48b3702bf4653aaf24b5d))
* **deps:** update frontend dependencies ([#452](https://github.com/sj-tech-sweden/stagewire/issues/452)) ([3250283](https://github.com/sj-tech-sweden/stagewire/commit/325028338b4ca5059334b17a9e0a3abc8b6739d2))
* read Stockwire video specs with the saved API key ([c32dc9c](https://github.com/sj-tech-sweden/stagewire/commit/c32dc9c1857e5437d831f12520b666dd7c9325f6))
* read Stockwire video specs with the saved API key ([d005e11](https://github.com/sj-tech-sweden/stagewire/commit/d005e11851706b8babfd6f7252967e26f02a459a))
* security fixes from the Dec 23 review (Link settings page, share links, logs, crew socket, sign-in limit) ([#442](https://github.com/sj-tech-sweden/stagewire/issues/442)) ([762e1a6](https://github.com/sj-tech-sweden/stagewire/commit/762e1a6d78ea51ac50cd74f13683fd2441e2a65b))
* **sso:** bind OIDC state to the browser, check the nonce, use PKCE ([#439](https://github.com/sj-tech-sweden/stagewire/issues/439)) ([285c4a8](https://github.com/sj-tech-sweden/stagewire/commit/285c4a8e5e3033b460525f578e01f10583501a94))
* **ui:** allow zoom and name the tab and buttons ([#464](https://github.com/sj-tech-sweden/stagewire/issues/464)) ([a8de971](https://github.com/sj-tech-sweden/stagewire/commit/a8de9715b015e95100699dfafd2c5ede93c0bad6))
* **web:** copy .npmrc into the image build so npm ci accepts Renovate lockfiles ([#450](https://github.com/sj-tech-sweden/stagewire/issues/450)) ([4456d69](https://github.com/sj-tech-sweden/stagewire/commit/4456d69a188692e54a6bb213a2759445d322f6d8))
* **web:** give every field its frame and name, and use the shared greys ([#469](https://github.com/sj-tech-sweden/stagewire/issues/469)) ([d3a2f25](https://github.com/sj-tech-sweden/stagewire/commit/d3a2f25563274392f49f2d3575b7cc7555e563b8))
* **web:** keep display screens readable when the browser prefers a light theme ([#468](https://github.com/sj-tech-sweden/stagewire/issues/468)) ([fd6df9b](https://github.com/sj-tech-sweden/stagewire/commit/fd6df9b88db607a4dc346b17e744a4a25b92bcd4))
* **web:** plot ruler always shows its unit; translate the last English-only labels ([#444](https://github.com/sj-tech-sweden/stagewire/issues/444)) ([334307a](https://github.com/sj-tech-sweden/stagewire/commit/334307ac0a972f2196db3ba064cccd77d3fdab67))
* **web:** usability and consistency tidy-up from the Dec 23 review ([#443](https://github.com/sj-tech-sweden/stagewire/issues/443)) ([3fb16a1](https://github.com/sj-tech-sweden/stagewire/commit/3fb16a165424602a9f289e14b56ace3191a20f02))


### Other

* **deps:** update dependency @sj-tech-sweden/ui to v0.6.1 ([#461](https://github.com/sj-tech-sweden/stagewire/issues/461)) ([f5c702a](https://github.com/sj-tech-sweden/stagewire/commit/f5c702a85b19eae3faaa43c0f543d359150b8c03))
* **deps:** update dependency axios to v1.23.0 ([299667f](https://github.com/sj-tech-sweden/stagewire/commit/299667f6f5aa22130e9dc57e05828bf8fddfada2))
* **deps:** update dependency axios to v1.23.0 ([278fdcf](https://github.com/sj-tech-sweden/stagewire/commit/278fdcf6589ba61c6ad4ac959f07eaa52a518045))
* **deps:** update dependency dompurify to v3.5.2 ([#410](https://github.com/sj-tech-sweden/stagewire/issues/410)) ([8ec5e32](https://github.com/sj-tech-sweden/stagewire/commit/8ec5e328084e5444d6a56ef6bcfa355e319f2839))
* **deps:** update dependency marked to v18.4.3 ([#415](https://github.com/sj-tech-sweden/stagewire/issues/415)) ([1eba620](https://github.com/sj-tech-sweden/stagewire/commit/1eba620cd8e176ba54a5753070e98732c4328271))
* **deps:** update dependency marked to v18.4.4 ([#417](https://github.com/sj-tech-sweden/stagewire/issues/417)) ([5b82f0d](https://github.com/sj-tech-sweden/stagewire/commit/5b82f0dc18ef9a6cc558ff691b042ce350674115))
* **deps:** update dependency vue-i18n to v11.6.0 ([#448](https://github.com/sj-tech-sweden/stagewire/issues/448)) ([1febf39](https://github.com/sj-tech-sweden/stagewire/commit/1febf39b6bfcea96aa1f000cbcb2ba895bd4fce0))
* **deps:** update frontend dependencies ([52b983b](https://github.com/sj-tech-sweden/stagewire/commit/52b983be7a08fe206f5ae2e6e068225ae6d27a69))
* **deps:** update frontend dependencies ([b26f387](https://github.com/sj-tech-sweden/stagewire/commit/b26f387e35fb93b573fc9319373da2bd2d021d1b))
* **deps:** update frontend dependencies ([#407](https://github.com/sj-tech-sweden/stagewire/issues/407)) ([f4a6ef0](https://github.com/sj-tech-sweden/stagewire/commit/f4a6ef04bff8eaea8d6e80a24098f7bfa4197351))
* **deps:** update frontend dependencies ([#409](https://github.com/sj-tech-sweden/stagewire/issues/409)) ([53735ce](https://github.com/sj-tech-sweden/stagewire/commit/53735ceff191d69adad5020b0f8feb2a38997a54))
* **deps:** update frontend dependencies ([#413](https://github.com/sj-tech-sweden/stagewire/issues/413)) ([5c31882](https://github.com/sj-tech-sweden/stagewire/commit/5c31882adb0b56f5066600b5e92a3a9e4f8067d7))
* describe the app as it is, clean up the roadmap ([#384](https://github.com/sj-tech-sweden/stagewire/issues/384)) ([365d3e8](https://github.com/sj-tech-sweden/stagewire/commit/365d3e859b88ab3170d57f668682ce0adad910af))
* describe the app as it is, move finished plans to history ([#384](https://github.com/sj-tech-sweden/stagewire/issues/384)) ([7bef3eb](https://github.com/sj-tech-sweden/stagewire/commit/7bef3ebebd422758e512c0d7561c3c6f61ff1835))
* install images from the lockfiles, multi-arch images, patch pypdf ([#433](https://github.com/sj-tech-sweden/stagewire/issues/433)) ([eb89ede](https://github.com/sj-tech-sweden/stagewire/commit/eb89ede9d56feaa0e7f145cfdfb578d7486700b8))
* logging, app version, API docs off in production, security headers ([#436](https://github.com/sj-tech-sweden/stagewire/issues/436)) ([8831b40](https://github.com/sj-tech-sweden/stagewire/commit/8831b400345d84c23154033075397a599d9a92c7))
* record the [#338](https://github.com/sj-tech-sweden/stagewire/issues/338) desk checks (GLD-80 meter tap, data paths) ([#438](https://github.com/sj-tech-sweden/stagewire/issues/438)) ([d8d8002](https://github.com/sj-tech-sweden/stagewire/commit/d8d80028092cd2e1dfc111cd622b9c28c75bfdac))
* self-hosting guide, production compose with Caddy, backups; lock migrations ([#434](https://github.com/sj-tech-sweden/stagewire/issues/434)) ([ce517e3](https://github.com/sj-tech-sweden/stagewire/commit/ce517e38fb4fb7075cccdb352969fbb5b6511f25))
* **ui:** use the shared dialogs, messages, lists and page headers ([#456](https://github.com/sj-tech-sweden/stagewire/issues/456)) ([0fcdee4](https://github.com/sj-tech-sweden/stagewire/commit/0fcdee4bdb801e9e230f430b7f9409a57dcb84b7))
* user-facing README and user guide with dark mode screenshots ([#460](https://github.com/sj-tech-sweden/stagewire/issues/460)) ([73814f6](https://github.com/sj-tech-sweden/stagewire/commit/73814f64f9b170ce118ff7c830d28e2192b7541e))
* **web:** use the shared design system ([#445](https://github.com/sj-tech-sweden/stagewire/issues/445)) ([b729be8](https://github.com/sj-tech-sweden/stagewire/commit/b729be83bf7cf22e02134093a16b5406b6694019))

## [1.26.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.25.0...stagewire-v1.26.0) (2026-12-17)


### Features

* check the console against the list from the job's Link tab ([246a159](https://github.com/sj-tech-sweden/stagewire/commit/246a159efc91b087f63f950fb50052ab1af29065))
* check the console against the list from the job's Link tab ([f6b1e97](https://github.com/sj-tech-sweden/stagewire/commit/f6b1e9735cd9f8dfa60b484672e5318eb24bd483))
* **lighting:** console patch export (MVR for grandMA3, QLC+ 5 workspace) ([6418397](https://github.com/sj-tech-sweden/stagewire/commit/641839799e37d1d7576ad93b678ec1d79a59d13a))
* **lighting:** console patch export, MVR for grandMA3 and QLC+ 5 workspace ([e4bdadc](https://github.com/sj-tech-sweden/stagewire/commit/e4bdadc89ad856e677fecfa999ca2a748f4e882b))
* **lighting:** read-only lighting network check through Link ([#387](https://github.com/sj-tech-sweden/stagewire/issues/387)) ([5459838](https://github.com/sj-tech-sweden/stagewire/commit/54598388056eb2b0d2c12580aac2359c1bbfbda6))
* **lighting:** read-only RDM patch check through Link ([#389](https://github.com/sj-tech-sweden/stagewire/issues/389)) ([883a72d](https://github.com/sj-tech-sweden/stagewire/commit/883a72da32d7ae6b07f4f21129d4733407ab3644))
* one sound list per Link, a searchable utility picker that shows status and lists ([accd3fa](https://github.com/sj-tech-sweden/stagewire/commit/accd3fa284e52f34e7700456cfe6f695e83e0f15))
* one sound list per Link, searchable utility picker with status and lists ([4e16d22](https://github.com/sj-tech-sweden/stagewire/commit/4e16d22455ae640de7e56cbccaae58c0a6a3a404))
* remove the FreeShow bridge ([#385](https://github.com/sj-tech-sweden/stagewire/issues/385)) ([64dcaca](https://github.com/sj-tech-sweden/stagewire/commit/64dcaca93c351ea314ce0a9b3f1f516b6895e6ab))
* remove the FreeShow bridge ([#385](https://github.com/sj-tech-sweden/stagewire/issues/385)) ([63dc88c](https://github.com/sj-tech-sweden/stagewire/commit/63dc88c3638de21eb1d425db2936eed243988cc1))
* the console check says which list it compared ([c83b025](https://github.com/sj-tech-sweden/stagewire/commit/c83b025b3ca2fb34037b2a1eb01a9f7e62462207))


### Bug Fixes

* chain the FreeShow cleanup migration after the lighting assignments one ([efe9d50](https://github.com/sj-tech-sweden/stagewire/commit/efe9d50233516c07a00b213067569ac1670d96e9))
* clean the old FreeShow settings out of Link's settings file on load ([3152800](https://github.com/sj-tech-sweden/stagewire/commit/315280011d120f49bdc0f806aea6f0f1999b5f12))
* the console is written only on Send to utility ([c1bf949](https://github.com/sj-tech-sweden/stagewire/commit/c1bf949587b2fcfe6889cdf497712d4a7afacd94))
* the console is written only on Send to utility ([60fe7c2](https://github.com/sj-tech-sweden/stagewire/commit/60fe7c22ca5f528a9a1f3c3d0b03d9d19173c573))


### Performance Improvements

* faster job edge derive, parity test, drop mirror naming ([#401](https://github.com/sj-tech-sweden/stagewire/issues/401)) ([f81a128](https://github.com/sj-tech-sweden/stagewire/commit/f81a12865e979bbe9399e5d2c1b1c7f2f7a5bef8))
* faster job edge derive, parity test, drop mirror naming ([#401](https://github.com/sj-tech-sweden/stagewire/issues/401)) ([609cd9f](https://github.com/sj-tech-sweden/stagewire/commit/609cd9fe2a487f691ba053e947d7cde4cb67b84d))


### Other

* **deps:** update dependency pinia to v4.1.1 ([ce2a210](https://github.com/sj-tech-sweden/stagewire/commit/ce2a2105804950e8d64d5f82359d85a1810e6d39))
* **deps:** update dependency pinia to v4.1.1 ([026bf97](https://github.com/sj-tech-sweden/stagewire/commit/026bf97e98c3e0e4540b35f03dfc831742f8e8f7))
* **deps:** update dependency vue-router to v5.7.2 ([26f2b0d](https://github.com/sj-tech-sweden/stagewire/commit/26f2b0d1c584baf5bd351e9d832de222dab1d9e7))
* **deps:** update dependency vue-router to v5.7.2 ([ce1fd0f](https://github.com/sj-tech-sweden/stagewire/commit/ce1fd0ff814b20c08fed831786a777671fb2e5d3))
* **web:** move ConsolePanel's Buses and Patch tabs into components ([#378](https://github.com/sj-tech-sweden/stagewire/issues/378)) ([3634a2a](https://github.com/sj-tech-sweden/stagewire/commit/3634a2a4b7d79fd4299baa36de65eced9f74b90d))
* **web:** move ConsolePanel's DCA, FX and Stereo links tabs into components ([#378](https://github.com/sj-tech-sweden/stagewire/issues/378)) ([c181bca](https://github.com/sj-tech-sweden/stagewire/commit/c181bca4332e6f361b8b698319628bcb823e53c5))
* **web:** move ConsolePanel's Faders and Profile tabs into components ([#378](https://github.com/sj-tech-sweden/stagewire/issues/378)) ([7e10e40](https://github.com/sj-tech-sweden/stagewire/commit/7e10e40e67f9babd888ded46021ba6b61ab41218))
* **web:** split ChannelListEditor, VideoEditor and DeviceInspector ([#378](https://github.com/sj-tech-sweden/stagewire/issues/378)) ([a677520](https://github.com/sj-tech-sweden/stagewire/commit/a677520501f31387d88388c77f07d445e0148e81))
* **web:** split ChannelListEditor, VideoEditor and DeviceInspector ([#378](https://github.com/sj-tech-sweden/stagewire/issues/378)) ([ec41eaf](https://github.com/sj-tech-sweden/stagewire/commit/ec41eafc5aa6a841004ef262750442b51de99ce8))
* **web:** split JobWorkspacePage.vue ([#378](https://github.com/sj-tech-sweden/stagewire/issues/378)) ([c26a742](https://github.com/sj-tech-sweden/stagewire/commit/c26a742bcebc0d9dd4ef6c676657b8bc8fb5b3da))
* **web:** split JobWorkspacePage.vue ([#378](https://github.com/sj-tech-sweden/stagewire/issues/378)) ([55fd158](https://github.com/sj-tech-sweden/stagewire/commit/55fd158a8849add8079670ca1cfe1f5f0556257c))
* **web:** split utils/workspace.js into utils/workspace/ ([#378](https://github.com/sj-tech-sweden/stagewire/issues/378)) ([ce8a3d3](https://github.com/sj-tech-sweden/stagewire/commit/ce8a3d312a5544289dd699d140dce6a4cfce1756))
* **web:** split utils/workspace.js into utils/workspace/ ([#378](https://github.com/sj-tech-sweden/stagewire/issues/378)) ([6cd189f](https://github.com/sj-tech-sweden/stagewire/commit/6cd189f8c848a7dfe1143070f4d3a657136dd58d))

## [1.25.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.24.0...stagewire-v1.25.0) (2026-12-16)


### Features

* a wide strip's R socket is occupied too ([#331](https://github.com/sj-tech-sweden/stagewire/issues/331)) ([63429c9](https://github.com/sj-tech-sweden/stagewire/commit/63429c902f64bfc0039774f1b912928c144f8b92))
* add a console's stereo inputs to a channel list, keep their desk names ([#312](https://github.com/sj-tech-sweden/stagewire/issues/312)) ([a57afff](https://github.com/sj-tech-sweden/stagewire/commit/a57afff7ec7e9f3bb9baf6927aecb7b9bb4fa944))
* add a console's stereo inputs to a channel list, keep their desk names ([#312](https://github.com/sj-tech-sweden/stagewire/issues/312)) ([bbf2a90](https://github.com/sj-tech-sweden/stagewire/commit/bbf2a908a1521665ae5252e1042af28fe68f87d9))
* add a similar device, wired like it, when a ripple runs out ([#332](https://github.com/sj-tech-sweden/stagewire/issues/332)) ([9cf43b0](https://github.com/sj-tech-sweden/stagewire/commit/9cf43b0dcd95a720154d2f97b073a99c32b12079))
* add a similar device, wired like it, when a ripple runs out ([#332](https://github.com/sj-tech-sweden/stagewire/issues/332)) ([b8b13c2](https://github.com/sj-tech-sweden/stagewire/commit/b8b13c27a040fee804b851dd8fa79e059433e121))
* channel templates for plot items ([#323](https://github.com/sj-tech-sweden/stagewire/issues/323)) ([#329](https://github.com/sj-tech-sweden/stagewire/issues/329)) ([bf23302](https://github.com/sj-tech-sweden/stagewire/commit/bf23302b54ac369932e58cb51d879298588660e6))
* channels on the plot item: inspector section, badge and list ([#325](https://github.com/sj-tech-sweden/stagewire/issues/325)) ([#349](https://github.com/sj-tech-sweden/stagewire/issues/349)) ([48a8f44](https://github.com/sj-tech-sweden/stagewire/commit/48a8f44cdfbd58056c696eac079d9c5a14afd783))
* clip warning on the display screens ([#347](https://github.com/sj-tech-sweden/stagewire/issues/347)) ([3f71112](https://github.com/sj-tech-sweden/stagewire/commit/3f711125ec267df57572f123950864db298fdca5))
* clip warning on the display screens ([#347](https://github.com/sj-tech-sweden/stagewire/issues/347)) ([cc2a6d7](https://github.com/sj-tech-sweden/stagewire/commit/cc2a6d7735671fd9941c53ae55be65d428b8c5bb))
* console drift report from Link ([#345](https://github.com/sj-tech-sweden/stagewire/issues/345)) ([9a58f46](https://github.com/sj-tech-sweden/stagewire/commit/9a58f4659b823ef8e362044000283c97c39ae4cb))
* console drift report from Link ([#345](https://github.com/sj-tech-sweden/stagewire/issues/345)) ([65cdbf6](https://github.com/sj-tech-sweden/stagewire/commit/65cdbf6a73d34003302a6f5c00c578a87df77b23))
* follow the console's PAFL in the channel list ([#339](https://github.com/sj-tech-sweden/stagewire/issues/339)) ([77361f3](https://github.com/sj-tech-sweden/stagewire/commit/77361f3ba07575737bb93d1ca2eef0e906443200))
* follow the console's PAFL in the channel list ([#339](https://github.com/sj-tech-sweden/stagewire/issues/339)) ([dc03670](https://github.com/sj-tech-sweden/stagewire/commit/dc03670449b4de3130dc9bb558940d43395e7fb6))
* line-check checklist ([#344](https://github.com/sj-tech-sweden/stagewire/issues/344)) ([85d118f](https://github.com/sj-tech-sweden/stagewire/commit/85d118f4c362561d6fdf31aa9355076d283e1f93))
* line-check checklist ([#344](https://github.com/sj-tech-sweden/stagewire/issues/344)) ([45e2df7](https://github.com/sj-tech-sweden/stagewire/commit/45e2df7c187d9fb4bf33cb054f056e28527dbb39))
* **link:** add Shure receivers by hand and show what a scan covers ([#372](https://github.com/sj-tech-sweden/stagewire/issues/372)) ([8e3a6c1](https://github.com/sj-tech-sweden/stagewire/commit/8e3a6c1e90941ee1e007f07671d2e31e2988332e))
* **link:** live mute updates from Mixing Station ([#346](https://github.com/sj-tech-sweden/stagewire/issues/346)) ([629b5d6](https://github.com/sj-tech-sweden/stagewire/commit/629b5d63ac2f1022219ffacd5a28b36313319643))
* **link:** live mute updates from Mixing Station ([#346](https://github.com/sj-tech-sweden/stagewire/issues/346)) ([029e5e8](https://github.com/sj-tech-sweden/stagewire/commit/029e5e8c3c4c2b8a5fbd16ce56007d57d028ce33))
* live level meters on the display screens ([#341](https://github.com/sj-tech-sweden/stagewire/issues/341)) ([2ea8e80](https://github.com/sj-tech-sweden/stagewire/commit/2ea8e80245caa3e93849fdf4d4c8baeab654d513))
* live level meters on the display screens ([#341](https://github.com/sj-tech-sweden/stagewire/issues/341)) ([7c954b1](https://github.com/sj-tech-sweden/stagewire/commit/7c954b169fb1045b23db55f2728c8ed548b3f526))
* live meters in the mic plan views ([#342](https://github.com/sj-tech-sweden/stagewire/issues/342)) ([a348666](https://github.com/sj-tech-sweden/stagewire/commit/a3486669156196ad9ca81dde173e614ed79253ce))
* live meters in the mic plan views ([#342](https://github.com/sj-tech-sweden/stagewire/issues/342)) ([ca8ceb8](https://github.com/sj-tech-sweden/stagewire/commit/ca8ceb8a9da7d8dd9d123b79a6669d1db063d4bc))
* mixer data for screens without a mic plan ([#343](https://github.com/sj-tech-sweden/stagewire/issues/343)) ([092ccdf](https://github.com/sj-tech-sweden/stagewire/commit/092ccdf6da7924b5e5ecc6c5b0bf28aaf1bf5b40))
* mixer data for screens without a mic plan ([#343](https://github.com/sj-tech-sweden/stagewire/issues/343)) ([86270b8](https://github.com/sj-tech-sweden/stagewire/commit/86270b832d232bf3f4bcb11d9408e28d67739d19))
* offer the console's stereo inputs when a preset or Stockwire profile is applied ([#312](https://github.com/sj-tech-sweden/stagewire/issues/312)) ([761f324](https://github.com/sj-tech-sweden/stagewire/commit/761f324dcc3104d395e4d5081016c1ee66e0d6ba))
* offer to ripple-patch channels the add dialog made ([#333](https://github.com/sj-tech-sweden/stagewire/issues/333)) ([1ed2cec](https://github.com/sj-tech-sweden/stagewire/commit/1ed2cec537af7a12e263c51c56580a62f308b58b))
* patch the channels an added item made ([#333](https://github.com/sj-tech-sweden/stagewire/issues/333)) ([ac08c8d](https://github.com/sj-tech-sweden/stagewire/commit/ac08c8dd38c4243a054c0a67adf73c4634081578))
* pick Stagewire or console per drift row ([#345](https://github.com/sj-tech-sweden/stagewire/issues/345)) ([831d675](https://github.com/sj-tech-sweden/stagewire/commit/831d675aa0b6d5247ddb10f6b015d9daaec7bc7a))
* plot items own several channels; move and bulk-move channels ([#327](https://github.com/sj-tech-sweden/stagewire/issues/327)) ([be19668](https://github.com/sj-tech-sweden/stagewire/commit/be196689df5a76998b96d3b3e1d081400b0be4af))
* print labels straight to a Brother QL over WebUSB, as stockwire-rental does ([#335](https://github.com/sj-tech-sweden/stagewire/issues/335)) ([6151d01](https://github.com/sj-tech-sweden/stagewire/commit/6151d01cbc5ea2d7baf46fd15974f5014982c2bb))
* rename and set a column on selected rows ([#334](https://github.com/sj-tech-sweden/stagewire/issues/334)) ([9a16b24](https://github.com/sj-tech-sweden/stagewire/commit/9a16b2473c80f7e69ab8693812ccf4d2c2a2576d))
* rename and set a column on selected rows ([#334](https://github.com/sj-tech-sweden/stagewire/issues/334)) ([8b92cd6](https://github.com/sj-tech-sweden/stagewire/commit/8b92cd661c52c78ce0fa22aa24e82f77a614f42f))
* ripple patch dialog ([#331](https://github.com/sj-tech-sweden/stagewire/issues/331)) ([13c4d5d](https://github.com/sj-tech-sweden/stagewire/commit/13c4d5d5e44c9cf0307208cdf57bba1ff4e7b739))
* ripple patch dialog for channels and buses ([#331](https://github.com/sj-tech-sweden/stagewire/issues/331)) ([6f0ccb5](https://github.com/sj-tech-sweden/stagewire/commit/6f0ccb594948d01a7b47941da04c8f91f5d3462f))
* ripple patch rules and endpoint ([#331](https://github.com/sj-tech-sweden/stagewire/issues/331)) ([f6101fc](https://github.com/sj-tech-sweden/stagewire/commit/f6101fc92227016b265c60974972723d9697ff81))
* ripple patch rules and endpoint ([#331](https://github.com/sj-tech-sweden/stagewire/issues/331)) ([9b282c5](https://github.com/sj-tech-sweden/stagewire/commit/9b282c53f01196b6ee8d3d7c78e1cdba64b1e7c4))
* shared selection between the stage plot and the channel list ([#324](https://github.com/sj-tech-sweden/stagewire/issues/324)) ([#330](https://github.com/sj-tech-sweden/stagewire/issues/330)) ([3037839](https://github.com/sj-tech-sweden/stagewire/commit/3037839212fb40153d14c64f82cda69d58c019c7))
* stagebox labels for QL printers and a box QR to the crew view ([#335](https://github.com/sj-tech-sweden/stagewire/issues/335)) ([2b2895c](https://github.com/sj-tech-sweden/stagewire/commit/2b2895c3c17df3bfe079d990b1a7afba6c51ea09))
* stagebox labels for QL printers and a box QR to the crew view ([#335](https://github.com/sj-tech-sweden/stagewire/issues/335)) ([eb489a9](https://github.com/sj-tech-sweden/stagewire/commit/eb489a9568437a1a6388b7b47103c5ed537295e8))
* viewers see the editors with every field disabled ([#369](https://github.com/sj-tech-sweden/stagewire/issues/369)) ([6c9ac38](https://github.com/sj-tech-sweden/stagewire/commit/6c9ac3891b1425f06d08d9dce922661cf1a1378f))


### Bug Fixes

* a plan reload no longer resets a mic need rule being typed ([bbbdeb4](https://github.com/sj-tech-sweden/stagewire/commit/bbbdeb49bcaa33be89b8e15bc84e1400968ebaec))
* bulk rows review findings ([#334](https://github.com/sj-tech-sweden/stagewire/issues/334)) ([9f08321](https://github.com/sj-tech-sweden/stagewire/commit/9f0832117b3b7f2ada03023981d84fcdaec17920))
* direct label printing review findings ([#335](https://github.com/sj-tech-sweden/stagewire/issues/335)) ([66e2bb6](https://github.com/sj-tech-sweden/stagewire/commit/66e2bb676e54d9a4e604b8113bfd2fa39c2fff8f))
* follow console PAFL and live mutes on a GLD; Link log level ([#371](https://github.com/sj-tech-sweden/stagewire/issues/371)) ([3dd9b6c](https://github.com/sj-tech-sweden/stagewire/commit/3dd9b6c30700f554297c65bdfdad3f45dec3c0e0))
* labels review findings ([#335](https://github.com/sj-tech-sweden/stagewire/issues/335)) ([276b3c0](https://github.com/sj-tech-sweden/stagewire/commit/276b3c040b3146225a043f24fabc984e49c5df6c))
* **link:** meter and mute native stereo inputs on their own strip ([#337](https://github.com/sj-tech-sweden/stagewire/issues/337)) ([#348](https://github.com/sj-tech-sweden/stagewire/issues/348)) ([40f6f5b](https://github.com/sj-tech-sweden/stagewire/commit/40f6f5b24c8947662e7dbecf2bf568b2e0e62c3d))
* placed-channel ripple review findings ([#333](https://github.com/sj-tech-sweden/stagewire/issues/333)) ([514c621](https://github.com/sj-tech-sweden/stagewire/commit/514c621dea9186fcbc784f2b0c0164e746024d0b))
* release review fixes, editor-only Link actions, multi-worker Link presence ([#365](https://github.com/sj-tech-sweden/stagewire/issues/365)) ([9134a16](https://github.com/sj-tech-sweden/stagewire/commit/9134a16c6b27ae27bcb6eeb46138b2917f8e67d9))
* review round for adding a similar device ([#332](https://github.com/sj-tech-sweden/stagewire/issues/332)) ([e120e50](https://github.com/sj-tech-sweden/stagewire/commit/e120e50bb56559f48b6e5764d686431b9a03d3cb))
* ripple dialog review findings ([#331](https://github.com/sj-tech-sweden/stagewire/issues/331)) ([264e775](https://github.com/sj-tech-sweden/stagewire/commit/264e7752749dddd358a9b1c856b42493a76a8240))
* ripple review findings ([#331](https://github.com/sj-tech-sweden/stagewire/issues/331)) ([a67068f](https://github.com/sj-tech-sweden/stagewire/commit/a67068f7a868e039debeb430bc55983060fb1587))
* security review: viewers read-only, sandboxed uploads, sign-in and SSO fixes ([#367](https://github.com/sj-tech-sweden/stagewire/issues/367)) ([8c737b9](https://github.com/sj-tech-sweden/stagewire/commit/8c737b9169299961aafa55469bca8f6e234babdc))
* stereo soft patch takes L and R, move dialog label, bulk column pickers ([#370](https://github.com/sj-tech-sweden/stagewire/issues/370)) ([2074226](https://github.com/sj-tech-sweden/stagewire/commit/2074226183962040f0bfc56526e58ec6c1777e58))
* stop the PWA from signing out after every break ([#368](https://github.com/sj-tech-sweden/stagewire/issues/368)) ([6069f39](https://github.com/sj-tech-sweden/stagewire/commit/6069f39a50a49dad27908c905b93ea40417ce9a5))
* throttle the meters watch mark per socket, and fix a test race ([#342](https://github.com/sj-tech-sweden/stagewire/issues/342)) ([dbcc748](https://github.com/sj-tech-sweden/stagewire/commit/dbcc748b8da3f2568979030c7123b78a24793324))


### Other

* applying the GLD preset offers its stereo inputs ([#312](https://github.com/sj-tech-sweden/stagewire/issues/312)) ([1884d8e](https://github.com/sj-tech-sweden/stagewire/commit/1884d8e23398ba0cefa2ec05a48d0020718a0d39))
* **deps:** update dependency vue-i18n to v11.5.2 ([#366](https://github.com/sj-tech-sweden/stagewire/issues/366)) ([a93f59d](https://github.com/sj-tech-sweden/stagewire/commit/a93f59d02d997fa4dfbc700d3f185530efe19681))

## [1.24.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.23.0...stagewire-v1.24.0) (2026-12-15)


### Features

* GLD stereo inputs, gang wording, and report buses with no strip ([7166e98](https://github.com/sj-tech-sweden/stagewire/commit/7166e98e87d5da71bd6b81c2c6a98bd95f541f73))
* GLD stereo inputs, gang wording, and report buses with no strip ([edaef1a](https://github.com/sj-tech-sweden/stagewire/commit/edaef1a8ba6d86fa7e5b72a84ba7f137517f09ca))
* **micplan:** "Give this mic to" takes several people ([edc1ab1](https://github.com/sj-tech-sweden/stagewire/commit/edc1ab15aec06fdc6cc385d548d3b62cdf2eb7de))
* **micplan:** "Give this mic to" takes several people ([e2fe04e](https://github.com/sj-tech-sweden/stagewire/commit/e2fe04ef368951baa33d80be33d291a9b99d398a))
* **micplan:** choose the people who share a mic on the mic tile ([df52093](https://github.com/sj-tech-sweden/stagewire/commit/df52093817431c00672c7567c2662836447e4bb9))
* **micplan:** lock the accepted plan by default ([f182a75](https://github.com/sj-tech-sweden/stagewire/commit/f182a75b041f589a5322bfd8a64d3307f25dee1a))
* **micplan:** set the mic plan by hand, save plans, lock the accepted one ([626577b](https://github.com/sj-tech-sweden/stagewire/commit/626577bbbe379e80510ed19488fca39c7435d855))
* **micplan:** set the mic plan by hand, save plans, lock the accepted one ([601f11b](https://github.com/sj-tech-sweden/stagewire/commit/601f11bdd935283a772a82bcc2dbae3d61d910fc))
* **micplan:** split a mic's rank from the wish for people ([7739554](https://github.com/sj-tech-sweden/stagewire/commit/7739554f098308f1fca99b855fa847218ed678b5))


### Bug Fixes

* GLD-80 and GLD-112 have 44 mono + 2 stereo inputs ([1ef8366](https://github.com/sj-tech-sweden/stagewire/commit/1ef83661fa24b4badbe6cc2cc4974f0b40fbb9a2))
* GLD-80 and GLD-112 have 44 mono + 2 stereo inputs, not 48 mono ([95c8d2e](https://github.com/sj-tech-sweden/stagewire/commit/95c8d2e482670e87ca038b68d13860792facc1bc))
* **link:** name both legs of a stereo pair on consoles that cannot link strips ([ae59155](https://github.com/sj-tech-sweden/stagewire/commit/ae591551fac4b5ddc74f8209cb44c34759cb0691))
* **link:** place bus names from the console's real layout, name both legs of a pair on a GLD ([faf2be5](https://github.com/sj-tech-sweden/stagewire/commit/faf2be5fea1a1aa852fd12bdc63619ed93bf518d))
* **link:** place bus names from the console's real layout, never on a GLD's stereo inputs ([5af7bbc](https://github.com/sj-tech-sweden/stagewire/commit/5af7bbc1c72b4f6a76702aee8ebfe6d1a1d0a0f8))
* **micplan:** a new "give this mic to" starts at priority 5 ([91b4a5a](https://github.com/sj-tech-sweden/stagewire/commit/91b4a5a6fc81fbb565ef26a924e14faa63c44a0a))
* **micplan:** a second pick in "Give this mic to" no longer drops the first ([46036f5](https://github.com/sj-tech-sweden/stagewire/commit/46036f580902b51323ce6f207e028251381f6d0f))
* **micplan:** list hand-set groups in the proposal's assignments ([7592539](https://github.com/sj-tech-sweden/stagewire/commit/7592539f95e547088b2809c18a3df51c9519a0c1))
* **micplan:** only a change to the plan's inputs lifts the lock ([706fc5b](https://github.com/sj-tech-sweden/stagewire/commit/706fc5ba7906906e02a99e3f1e2747338cbd8544))
* **micplan:** the lock holds against rundown changes, not the user's own ([8114d5b](https://github.com/sj-tech-sweden/stagewire/commit/8114d5be59f657f8e38dd90013d15ae16bb221b8))
* native stereo inputs take two channel numbers ([589fe20](https://github.com/sj-tech-sweden/stagewire/commit/589fe20409f0989bcb73368fbcfab2311931f7ac))


### Other

* **deps:** update dependency marked to v18.4.2 ([9e54644](https://github.com/sj-tech-sweden/stagewire/commit/9e54644e342c1bf29c693f950d0787fb5d277791))
* **deps:** update dependency marked to v18.4.2 ([e47d63f](https://github.com/sj-tech-sweden/stagewire/commit/e47d63f3c9ab880ffaf032eb567f1841286471b1))
* **deps:** update dependency vue-i18n to v11.5.1 ([862ea59](https://github.com/sj-tech-sweden/stagewire/commit/862ea596d59724fa9c5236e73a93f7504bf45847))
* **deps:** update dependency vue-i18n to v11.5.1 ([b2a7d73](https://github.com/sj-tech-sweden/stagewire/commit/b2a7d737db49e4f4c59dad8fbf1bf8785d86265d))
* **micplan:** remove the manual plan endpoint; restore pins are temporary ([512b82a](https://github.com/sj-tech-sweden/stagewire/commit/512b82adbb1f3376f3dbc78e8017870cb0c86c1a))
* **micplan:** use the Plan-mode review button in the saved-plan test ([32ec834](https://github.com/sj-tech-sweden/stagewire/commit/32ec8348b818a65702e5ae590189289087333859))
* **micplan:** wait for each wish to be saved before the next edit ([00521fa](https://github.com/sj-tech-sweden/stagewire/commit/00521facf220232789c8e9b918d9493e7ec35fca))

## [1.23.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.22.0...stagewire-v1.23.0) (2026-12-14)


### Features

* mic plan overview puts the mic pool summary on its own page ([2cadb70](https://github.com/sj-tech-sweden/stagewire/commit/2cadb70c0a6efb69968d7b72eb11f8deb8be021b))
* Mic plan overview report (one row per song + mic pool summary) ([62011ad](https://github.com/sj-tech-sweden/stagewire/commit/62011addcf63fb233153993cb5de9e33ff1c436a))
* Mic plan overview report with one row per song and a mic pool summary ([b8e75bb](https://github.com/sj-tech-sweden/stagewire/commit/b8e75bbfebe11e3c1ead9a9c76199244b6445191))


### Bug Fixes

* rename a letterhead and make the default star unambiguous ([9f04292](https://github.com/sj-tech-sweden/stagewire/commit/9f04292d22f1917c60ad3f472a714540a1a1ed06))

## [1.22.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.21.1...stagewire-v1.22.0) (2026-12-14)


### Features

* built-in mic plan report template ([71be7af](https://github.com/sj-tech-sweden/stagewire/commit/71be7af6c1bb6432707793c0e9153d2d58c013e4))
* built-in mic plan report template ([422d104](https://github.com/sj-tech-sweden/stagewire/commit/422d104d8605ffaf15b751366da2fb56cce4d07d))
* Follow scrolls only the display mic plan card, with a song limit ([73893f6](https://github.com/sj-tech-sweden/stagewire/commit/73893f626a596b9190103e3174286f800ff87b0b))
* Follow scrolls only the display mic plan card, with a song limit ([11ab8fe](https://github.com/sj-tech-sweden/stagewire/commit/11ab8fefa1be94304348ab97b9fbb37f5d47a48a))
* Now/Next badges and a Follow setting on the display mic plan ([d0133c9](https://github.com/sj-tech-sweden/stagewire/commit/d0133c9315fb92eaea9183ab2635788f4a1a5d8d))
* Now/Next badges and a Follow setting on the display mic plan ([9a3f903](https://github.com/sj-tech-sweden/stagewire/commit/9a3f903b16a5bfac2172d4333a5cf7cf29070c27))
* per-screen language for display screens ([1b98663](https://github.com/sj-tech-sweden/stagewire/commit/1b986630d006f3f0b6474cbbb83db38c1c81f32e))
* per-screen language for display screens ([99c70c5](https://github.com/sj-tech-sweden/stagewire/commit/99c70c551601c32f08d7d5bda7b56df4ffb771e1))
* show who hands a mic to whom ([b037bc9](https://github.com/sj-tech-sweden/stagewire/commit/b037bc96257d4352cc9931519183c11dfd50a8b7))
* show who hands a mic to whom in the mic plan and changeover widget ([63d3868](https://github.com/sj-tech-sweden/stagewire/commit/63d38687605b4ed5828fd5c8372f65733873ed70))
* Stockwire venue mapping and job field sync ([#293](https://github.com/sj-tech-sweden/stagewire/issues/293)) ([f79fa74](https://github.com/sj-tech-sweden/stagewire/commit/f79fa74d7743b95e7cf7053bb8ef783480a4bacb))
* Stockwire venue mapping and job field sync ([#293](https://github.com/sj-tech-sweden/stagewire/issues/293)) ([fb242b1](https://github.com/sj-tech-sweden/stagewire/commit/fb242b16a9b908eddf3d77a301e23b659eb0e230))
* whole mic plan overview (matrix and full view) ([fcf96e5](https://github.com/sj-tech-sweden/stagewire/commit/fcf96e59eeb97e72c266272b8bc043fb763f80fd))
* whole mic plan overview with matrix and full view ([12dc69a](https://github.com/sj-tech-sweden/stagewire/commit/12dc69a0f824c241e34c01d500a3c8b91b390331))


### Bug Fixes

* one rule for what counts as a mic change in every view ([3c53617](https://github.com/sj-tech-sweden/stagewire/commit/3c5361766a6ef88c7326856510fa9dec7aa7754f))
* one rule for what counts as a mic change in every view ([6bab90e](https://github.com/sj-tech-sweden/stagewire/commit/6bab90e2106b7f139ddf0f7825bcde44558fdc7b))


### Other

* **deps:** update dependency eslint to v10.17.0 ([9d19d97](https://github.com/sj-tech-sweden/stagewire/commit/9d19d97a4d021691144cf2607374710af705189c))
* **deps:** update dependency eslint to v10.17.0 ([4f1b53d](https://github.com/sj-tech-sweden/stagewire/commit/4f1b53daea629707a6d162a01ababb110d57611d))
* **deps:** update dependency prettier to v3.10.3 ([49387e5](https://github.com/sj-tech-sweden/stagewire/commit/49387e54bd45084653539a7f5602804c907ad9e5))
* **deps:** update dependency prettier to v3.10.3 ([73e809b](https://github.com/sj-tech-sweden/stagewire/commit/73e809b553fcd2cf02685aa032e56bc415c5d1e5))
* **deps:** update dependency vue-i18n to v11.5.0 ([#300](https://github.com/sj-tech-sweden/stagewire/issues/300)) ([5e07f8a](https://github.com/sj-tech-sweden/stagewire/commit/5e07f8a13cfec4736efa068693beb4d5708f0dec))
* **deps:** update dependency vue-router to v5.7.1 ([a5f1d0f](https://github.com/sj-tech-sweden/stagewire/commit/a5f1d0fea7a94e570a4d44dc7ad8125dfe5908de))
* **deps:** update dependency vue-router to v5.7.1 ([c5defec](https://github.com/sj-tech-sweden/stagewire/commit/c5defec09dda6b7cba5ff4cecc45cb7822754a4a))
* make the e2e shards actually split the suite ([e8e8a19](https://github.com/sj-tech-sweden/stagewire/commit/e8e8a196352c39c2235c374bf09e4a3d4fa503c6))
* pin only the Anna to Cia handover in the mic plan e2e ([ad13057](https://github.com/sj-tech-sweden/stagewire/commit/ad130574744b0d8c8cad6d9b9581935401a3184b))
* run e2e as four shards, and wait for the supply before adding a panel in the venue power test ([d7b6aa1](https://github.com/sj-tech-sweden/stagewire/commit/d7b6aa1e10da995d0ffadc51906a728ebb9ccde6))
* shard e2e in four, and fix the flaky venue power tree test ([8842d7b](https://github.com/sj-tech-sweden/stagewire/commit/8842d7bc8e04d5a55ecb25691b90a6e9ec93a148))
* sign in through the API instead of the form in e2e ([452e27f](https://github.com/sj-tech-sweden/stagewire/commit/452e27fe0ee4d6b9022c3180bcdec0c19a1f400b))

## [1.21.1](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.21.0...stagewire-v1.21.1) (2026-12-11)


### Bug Fixes

* a device with several outputs on one connector group can feed several channels ([8ac7d58](https://github.com/sj-tech-sweden/stagewire/commit/8ac7d58672db0d91e8d060442466e63f5006772e))
* a device with several outputs on one connector group can feed several channels ([c773cb0](https://github.com/sj-tech-sweden/stagewire/commit/c773cb0238e26254c6664f543e8acb40b9d388bb))
* catalog drawer no longer crashes when search returns no facets ([a0b4a97](https://github.com/sj-tech-sweden/stagewire/commit/a0b4a9764643904335d1bfb5c1982f41caae5dd1))
* catch up after a lost connection, readable crew view in light mode, safe job creation ([bf3f5f7](https://github.com/sj-tech-sweden/stagewire/commit/bf3f5f7d40dfa718a3b16de753963ff42e5ec587))
* catch up after a lost connection, readable crew view in light mode, safe job creation ([29fc73d](https://github.com/sj-tech-sweden/stagewire/commit/29fc73d1d630302e51dbb2ba4a51d7555320f394))
* minor backlog: translations, 404 page, POST /jobs venue_id, env-config ([a5c18b6](https://github.com/sj-tech-sweden/stagewire/commit/a5c18b6685fb0d85e8b59796d78b8401f49948f8))
* minor backlog: translations, 404 page, POST /jobs venue_id, env-config ([85ea626](https://github.com/sj-tech-sweden/stagewire/commit/85ea62626e7ced787e3c2d3bd657af0a103e1dfa))
* only the newest venue power load is applied ([ded8e17](https://github.com/sj-tech-sweden/stagewire/commit/ded8e17a3208a12741c08c6284c9725d4086a0df))
* phone usability for the base rig, plot toolbar and job header ([181614e](https://github.com/sj-tech-sweden/stagewire/commit/181614e8c37367071cbdb363641554a9472ee0fd))
* phone usability for the base rig, plot toolbar and job header ([711cd00](https://github.com/sj-tech-sweden/stagewire/commit/711cd0048d6e682aab4db40cd7a1eaa3b69043ad))
* report failures, guard double saves and close realtime gaps ([585e9b4](https://github.com/sj-tech-sweden/stagewire/commit/585e9b4762b4532ea22fae2bf0983946a848b391))
* report failures, guard double saves and close realtime gaps ([f80f272](https://github.com/sj-tech-sweden/stagewire/commit/f80f272445ad69c5d9d3aecf3240ddca2c86072b))


### Other

* **deps:** update dependency vue-i18n to v11.4.29 ([3c886e7](https://github.com/sj-tech-sweden/stagewire/commit/3c886e728342d02b8dc5ccb13596d0c6b053f455))
* **deps:** update dependency vue-i18n to v11.4.29 ([6c069e5](https://github.com/sj-tech-sweden/stagewire/commit/6c069e5b285e55cd8c78f7a7f560b1786fa78015))
* **deps:** update frontend dependencies ([dd8e0ce](https://github.com/sj-tech-sweden/stagewire/commit/dd8e0ce17e6d0353cc8aebef7057d481608df35c))
* **deps:** update frontend dependencies ([39d92e6](https://github.com/sj-tech-sweden/stagewire/commit/39d92e60a2149d77cbefe734f38ac1d42e8b8b2a))
* faster, cheaper e2e runs with progress in the log ([dfb3f08](https://github.com/sj-tech-sweden/stagewire/commit/dfb3f086bcd5957a0001f5d90425994998bb495e))
* faster, cheaper e2e runs with progress in the log ([0ad85d7](https://github.com/sj-tech-sweden/stagewire/commit/0ad85d7a6c7c1a6a9bfd748aa960d8edfb1022fa))
* merge near-duplicate e2e tests ([184f02f](https://github.com/sj-tech-sweden/stagewire/commit/184f02f853f85828f05f9fb243d02b615b528e8c))
* merge near-duplicate e2e tests ([ab234b9](https://github.com/sj-tech-sweden/stagewire/commit/ab234b96c2b84a47e1ffa4f6cd7560f6f0e44608))
* wait for the phone catalog before measuring it ([f6224da](https://github.com/sj-tech-sweden/stagewire/commit/f6224dafef29e54e0699f577b73631408303f4be))

## [1.21.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.20.0...stagewire-v1.21.0) (2026-12-10)


### Features

* 3D placement and a 3D view ([#269](https://github.com/sj-tech-sweden/stagewire/issues/269), phase 4) ([793e43c](https://github.com/sj-tech-sweden/stagewire/commit/793e43cb73c74e6c152fd20de2f99704e1d39e1e))
* 3D placement and a 3D view ([#269](https://github.com/sj-tech-sweden/stagewire/issues/269), phase 4) ([3ac20f6](https://github.com/sj-tech-sweden/stagewire/commit/3ac20f65333882f7ad8538f5786aa18f61cf1fc7))
* acoustics over roofs and floors ([#269](https://github.com/sj-tech-sweden/stagewire/issues/269), phase 3) ([c9121d0](https://github.com/sj-tech-sweden/stagewire/commit/c9121d0e7ba5b9ae83e6bdc908fad652eb6336ce))
* acoustics over roofs and floors ([#269](https://github.com/sj-tech-sweden/stagewire/issues/269), phase 3) ([dc2e1b7](https://github.com/sj-tech-sweden/stagewire/commit/dc2e1b76827805844fb50b8c01215987cf6ae30e))
* **api:** roofs and floors as planar surfaces ([#269](https://github.com/sj-tech-sweden/stagewire/issues/269), phase 1) ([ddc2c68](https://github.com/sj-tech-sweden/stagewire/commit/ddc2c6869eca66a34e61cf22abdc5a016e305409))
* **api:** roofs and floors as planar surfaces ([#269](https://github.com/sj-tech-sweden/stagewire/issues/269), phase 1) ([65b42ad](https://github.com/sj-tech-sweden/stagewire/commit/65b42ad2efd437c4c2317413ed5d89321a356e8e))
* footprint depth, Stockwire heights, walls, camera/projector views, aiming and keystone in 3D ([#269](https://github.com/sj-tech-sweden/stagewire/issues/269)) ([714f094](https://github.com/sj-tech-sweden/stagewire/commit/714f09496bb032c6c64309f623637291ec39b88e))
* footprint depth, Stockwire heights, walls, camera/projector views, aiming and keystone in 3D ([#269](https://github.com/sj-tech-sweden/stagewire/issues/269)) ([6ad49cc](https://github.com/sj-tech-sweden/stagewire/commit/6ad49cc34539aa63dbd8c96f296afd49ba41ea8c))
* two channels can share a source device, one output each (stereo DI / linebox) ([41b154c](https://github.com/sj-tech-sweden/stagewire/commit/41b154cebf9931425b50609d48806569cba0e040))
* two channels can share a source device, one output each (stereo DI / linebox) ([3e801bc](https://github.com/sj-tech-sweden/stagewire/commit/3e801bc81b4f138f3b11f50685e43aec346e27ba))
* walls reflect in the level map, with a material per side and an open-air switch ([#269](https://github.com/sj-tech-sweden/stagewire/issues/269)) ([4ce8386](https://github.com/sj-tech-sweden/stagewire/commit/4ce8386a2a091f61fc3272a7e96c9134a92f7eac))
* walls reflect in the level map, with a material per side and an open-air switch ([#269](https://github.com/sj-tech-sweden/stagewire/issues/269)) ([6b9c949](https://github.com/sj-tech-sweden/stagewire/commit/6b9c9490402a4e274bc3759859ac317b89a7a451))
* **web:** roofs and floors editor, levels on the plot ([#269](https://github.com/sj-tech-sweden/stagewire/issues/269), phase 2) ([dd85799](https://github.com/sj-tech-sweden/stagewire/commit/dd857991fed5f128f40aa209ecc3f621764952cd))
* **web:** roofs and floors editor, levels on the plot ([#269](https://github.com/sj-tech-sweden/stagewire/issues/269), phase 2) ([dd51b0f](https://github.com/sj-tech-sweden/stagewire/commit/dd51b0fba2670c2742c7c2dde8799f93c1dce9a4))


### Bug Fixes

* review findings across roofs, floors, acoustics and 3D placement ([#269](https://github.com/sj-tech-sweden/stagewire/issues/269)) ([662b22a](https://github.com/sj-tech-sweden/stagewire/commit/662b22ae0999971bdc6159671652fd32b75121cd))
* **web:** drop the duplicate imports left by the merge in the base rig page ([57067a1](https://github.com/sj-tech-sweden/stagewire/commit/57067a1ae0ed3e1d1e65e57d0535d964d9fbf0a3))
* **web:** fit the base rig map to its real column, including the free border ([#274](https://github.com/sj-tech-sweden/stagewire/issues/274)) ([dba3e32](https://github.com/sj-tech-sweden/stagewire/commit/dba3e32274b9b65884d86c9be464efb0b221cc92))
* **web:** keep "For" on its channel after a patch in the inspector ([c2a2f49](https://github.com/sj-tech-sweden/stagewire/commit/c2a2f49e3d0fe7c88c61362fad61d93b833d1770))
* **web:** keep air around the venue walls in fit mode ([#274](https://github.com/sj-tech-sweden/stagewire/issues/274)) ([b63e03a](https://github.com/sj-tech-sweden/stagewire/commit/b63e03aeba0253463aef3fe46a9f3ad4bf77dc69))
* **web:** keep air around the venue walls in fit mode ([#274](https://github.com/sj-tech-sweden/stagewire/issues/274)) ([81c32a5](https://github.com/sj-tech-sweden/stagewire/commit/81c32a5101b470d3acf4be5fa79ce961f52866d1))


### Other

* **deps:** update dependency konva to v10.14.0 ([db2401d](https://github.com/sj-tech-sweden/stagewire/commit/db2401dd913b415703b34cd326005eac1598aa3b))
* **deps:** update dependency konva to v10.14.0 ([64d882b](https://github.com/sj-tech-sweden/stagewire/commit/64d882ba0c1d0960fc5a257fac812739e4a1f6ae))
* **deps:** update dependency vue-i18n to v11.4.28 ([fecb29a](https://github.com/sj-tech-sweden/stagewire/commit/fecb29a3dbae0bf059595e43cd2eb9fff09d435a))
* **deps:** update dependency vue-i18n to v11.4.28 ([62888c3](https://github.com/sj-tech-sweden/stagewire/commit/62888c33711b83f0584ff19c30a72bbc825f2226))

## [1.20.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.19.0...stagewire-v1.20.0) (2026-12-09)


### Features

* unified patching with exact sockets ([#263](https://github.com/sj-tech-sweden/stagewire/issues/263)) ([#265](https://github.com/sj-tech-sweden/stagewire/issues/265)) ([2a489ac](https://github.com/sj-tech-sweden/stagewire/commit/2a489ac2c600dad57a365c4e5446ce6e13a5e1eb))
* venue base rig patches like a job ([#267](https://github.com/sj-tech-sweden/stagewire/issues/267)) ([#270](https://github.com/sj-tech-sweden/stagewire/issues/270)) ([0c69b94](https://github.com/sj-tech-sweden/stagewire/commit/0c69b9401ce556c227b47b66434caac612c5127a))


### Bug Fixes

* **security:** CodeQL alerts (ReDoS, workflow permissions) ([86ce4a4](https://github.com/sj-tech-sweden/stagewire/commit/86ce4a46635eef46c04b53f3a23b32a33da244f2))
* **security:** linear name split, read-only CI token, explain the discovery bind ([d06bf16](https://github.com/sj-tech-sweden/stagewire/commit/d06bf167bb658ca3faa6faeae23d05f55c47f786))
* **web:** crew stage map fits all content, pans/zooms on touch, routes cables, shows presets ([a2bea8f](https://github.com/sj-tech-sweden/stagewire/commit/a2bea8fad1f11dbdc58591c5beedad761a776123))
* **web:** crew stage map fits all content, pans/zooms on touch, routes cables, shows presets ([8670035](https://github.com/sj-tech-sweden/stagewire/commit/8670035c35556769f8aea383a5a6b0c946da78ff)), closes [#262](https://github.com/sj-tech-sweden/stagewire/issues/262)
* **web:** let the stage plot zoom in well past its fitted view ([#268](https://github.com/sj-tech-sweden/stagewire/issues/268)) ([#271](https://github.com/sj-tech-sweden/stagewire/issues/271)) ([9e236c8](https://github.com/sj-tech-sweden/stagewire/commit/9e236c8be59dd5436475f59fa39ed0cbf6ea757b))
* **web:** make Space and the hand tool pan reliably on the stage plot ([7218e23](https://github.com/sj-tech-sweden/stagewire/commit/7218e2346647ccad3a7b8e7ecfccbefa65c9c22f))
* **web:** make Space and the hand tool pan reliably on the stage plot ([36e6b11](https://github.com/sj-tech-sweden/stagewire/commit/36e6b119d9943d5939bfba7f81f6340ab680e902))

## [1.19.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.18.0...stagewire-v1.19.0) (2026-12-08)


### Features

* **web:** routed cables for every device run, gear looks and soft-patch fixes ([8f20b40](https://github.com/sj-tech-sweden/stagewire/commit/8f20b40dc50c9e78dd14b1d62f90cc414760c0ca))
* **web:** routed cables for every device run, gear looks and soft-patch fixes on the stage plot ([d227175](https://github.com/sj-tech-sweden/stagewire/commit/d227175d36701f53b64b07ab98d64c63f3163afd))


### Other

* **web:** update e2e for the gear preset default sizes ([6e29f87](https://github.com/sj-tech-sweden/stagewire/commit/6e29f8764c6bcabd6afcffffd988ad14fe4907ff))

## [1.18.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.17.0...stagewire-v1.18.0) (2026-12-08)


### Features

* **display:** a mic plan card by song, with a scope and chosen custom fields (issue [#199](https://github.com/sj-tech-sweden/stagewire/issues/199)) ([d4a8c08](https://github.com/sj-tech-sweden/stagewire/commit/d4a8c08890b893345ae1841102295eb6ec6cd5ca))
* **display:** changeover card from the rundown (issue [#199](https://github.com/sj-tech-sweden/stagewire/issues/199), phase 2b) ([ffb91c5](https://github.com/sj-tech-sweden/stagewire/commit/ffb91c5086f4bbc1d9da28256e473152f98ebc26))
* **display:** channel mute on the screens, read from Mixing Station (issue [#199](https://github.com/sj-tech-sweden/stagewire/issues/199), phase 2d) ([27228e5](https://github.com/sj-tech-sweden/stagewire/commit/27228e5b6b8020bc81ed98cc5f046ecf248ad7e2))
* **display:** channel signal and the line-check matrix (issue [#199](https://github.com/sj-tech-sweden/stagewire/issues/199), phase 2d) ([0d4035e](https://github.com/sj-tech-sweden/stagewire/commit/0d4035ef6ac4f31ddfbc11cad4da3ac0fb000229))
* **display:** clock widget; Link reports its protocol number as its version (issue [#199](https://github.com/sj-tech-sweden/stagewire/issues/199)) ([e6f6882](https://github.com/sj-tech-sweden/stagewire/commit/e6f6882664b4c897e0030c547592c4101101d145))
* **display:** custom views with a live editor, the running order from Link, and a Link health fix (issue [#199](https://github.com/sj-tech-sweden/stagewire/issues/199)) ([0e2875e](https://github.com/sj-tech-sweden/stagewire/commit/0e2875e3740d5ad590d8b1bfae71531eade493fb))
* **display:** FreeShow output on the screens (issue [#199](https://github.com/sj-tech-sweden/stagewire/issues/199), phase 2e) ([58393f1](https://github.com/sj-tech-sweden/stagewire/commit/58393f1489110d83fad038e99704d2687d99f39c))
* **display:** FreeShow show name and slide on the screens, verified live (issue [#199](https://github.com/sj-tech-sweden/stagewire/issues/199), phase 2e) ([a242306](https://github.com/sj-tech-sweden/stagewire/commit/a24230698d0f40c8c2b63d842038b91d5cdbe776))
* **display:** live Ontime timer and Shure levels on display screens (issue [#199](https://github.com/sj-tech-sweden/stagewire/issues/199), phase 2a) ([cfebc65](https://github.com/sj-tech-sweden/stagewire/commit/cfebc6592b67a4192648f7f2f7020312c12b7f59))
* **display:** run of show, custom fields and Link health on the screens (issue [#199](https://github.com/sj-tech-sweden/stagewire/issues/199), phase 2f) ([e7dcb3c](https://github.com/sj-tech-sweden/stagewire/commit/e7dcb3c09bd963c3ea9e5d1bccba444d768ea7c9))
* **display:** screens phase 1–2, clock widget, Link version = protocol (issue [#199](https://github.com/sj-tech-sweden/stagewire/issues/199)) ([093fa93](https://github.com/sj-tech-sweden/stagewire/commit/093fa934ddf191b21126d0687c58ca4d11fc54f5))
* **display:** showday display screens, phase 1 (issue [#199](https://github.com/sj-tech-sweden/stagewire/issues/199)) ([f5e70a7](https://github.com/sj-tech-sweden/stagewire/commit/f5e70a70e29d6da96562eff8e5374ac4f9acfe37))
* **display:** showday display screens, phase 1 (issue [#199](https://github.com/sj-tech-sweden/stagewire/issues/199)) ([6276765](https://github.com/sj-tech-sweden/stagewire/commit/627676524419526acd21ead19070b66bfb02e18a))
* **shure:** Shure wireless integration — foundation (issue [#198](https://github.com/sj-tech-sweden/stagewire/issues/198)) ([#250](https://github.com/sj-tech-sweden/stagewire/issues/250)) ([9227e02](https://github.com/sj-tech-sweden/stagewire/commit/9227e02d1246ce4b68aa1c6946ef7817157944e1))
* **shure:** transmitter battery bars for display screens (issue [#199](https://github.com/sj-tech-sweden/stagewire/issues/199), phase 2c) ([5013dc1](https://github.com/sj-tech-sweden/stagewire/commit/5013dc100224c559b5bf631a81c8057bc36a5ad1))
* **video:** FreeShow bridge — video I/O modelling + Link plugin (issue [#195](https://github.com/sj-tech-sweden/stagewire/issues/195)) ([#248](https://github.com/sj-tech-sweden/stagewire/issues/248)) ([7b90474](https://github.com/sj-tech-sweden/stagewire/commit/7b904749dbd7b0da3aaf0ed46ca9c71cab6abd97))
* **web:** better instrument and gear icons, one outlet icon, upright labels, keep placement on convert ([#251](https://github.com/sj-tech-sweden/stagewire/issues/251)) ([eee3264](https://github.com/sj-tech-sweden/stagewire/commit/eee32640f0915e55fb8df5bb6f3864718bdd6f01))
* **web:** link the job workspace to its Displays page ([09c2c2b](https://github.com/sj-tech-sweden/stagewire/commit/09c2c2be69b96d058bfa6badd8a4be4f1e8e2130))


### Bug Fixes

* **display:** clear the screen page's timers on unmount; document phase 2 (issue [#199](https://github.com/sj-tech-sweden/stagewire/issues/199)) ([452c5fa](https://github.com/sj-tech-sweden/stagewire/commit/452c5fa6778587e168c214983114afbf4f75ed4a))
* **display:** the mic plan card does not depend on the running order alone (issue [#199](https://github.com/sj-tech-sweden/stagewire/issues/199)) ([0b94efd](https://github.com/sj-tech-sweden/stagewire/commit/0b94efdf61d4737d7f0fc6ed2b981b4ba0328eb6))
* **display:** the view editor fills the screen (issue [#199](https://github.com/sj-tech-sweden/stagewire/issues/199)) ([08a3079](https://github.com/sj-tech-sweden/stagewire/commit/08a307949ecc2daccc0402015118097a0cee7caa))
* **link:** follow Ontime for any watched plan; protocol 19 (issue [#199](https://github.com/sj-tech-sweden/stagewire/issues/199)) ([95a3793](https://github.com/sj-tech-sweden/stagewire/commit/95a3793f076dcd26e808783870d67dcc48228e7d))
* **link:** hold channel signal through quiet gaps (issue [#199](https://github.com/sj-tech-sweden/stagewire/issues/199), phase 2d) ([9ef1748](https://github.com/sj-tech-sweden/stagewire/commit/9ef1748c6f0fed3a358f73f297b84492769ec8d7))
* **web:** make the console Buses tab and other console views usable on phones ([#245](https://github.com/sj-tech-sweden/stagewire/issues/245)) ([6005d88](https://github.com/sj-tech-sweden/stagewire/commit/6005d88e2a00fdfe63fbb194357a8be3673873e7))
* **web:** one releases/latest link for downloading Link ([097b8a7](https://github.com/sj-tech-sweden/stagewire/commit/097b8a74e13c58c85904c04e54f964372c9257cb))
* **web:** one releases/latest link for downloading Link (fixes [#253](https://github.com/sj-tech-sweden/stagewire/issues/253)) ([6e62436](https://github.com/sj-tech-sweden/stagewire/commit/6e62436e95189298144e30592ef1b277fbb1a9fe))


### Other

* **deps:** update dependency vue-i18n to v11.4.26 ([#246](https://github.com/sj-tech-sweden/stagewire/issues/246)) ([307d430](https://github.com/sj-tech-sweden/stagewire/commit/307d4308495574045f3ea54465733930ff5dd5fa))
* **deps:** update frontend dependencies ([8d5e9e7](https://github.com/sj-tech-sweden/stagewire/commit/8d5e9e7482d70fe4b3a4ab22778ae9b4474c4c0f))
* **deps:** update frontend dependencies ([ed71a84](https://github.com/sj-tech-sweden/stagewire/commit/ed71a8470a7c3567c12a7dbe8b10ce68b91a0acf))
* **sync:** drive websocket tests on the test loop instead of TestClient ([b1abc55](https://github.com/sj-tech-sweden/stagewire/commit/b1abc55c08385f76933d1b71e2dabcc904e51ba7))
* **sync:** drive websocket tests on the test loop instead of TestClient ([b88d0ee](https://github.com/sj-tech-sweden/stagewire/commit/b88d0eedd0c779f81086244e79938d9951d5ea21))
* **sync:** move the last TestClient websocket tests onto the test loop ([f8982af](https://github.com/sj-tech-sweden/stagewire/commit/f8982afbcb4a60108f581e3fd395c46c143884de))

## [1.17.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.16.0...stagewire-v1.17.0) (2026-12-06)


### Features

* **audio:** convert Stockwire speakers to plot speakers and overlay acoustic maps ([#242](https://github.com/sj-tech-sweden/stagewire/issues/242)) ([efaa688](https://github.com/sj-tech-sweden/stagewire/commit/efaa688598596d78691d8f91524c33ea91a01b19))
* **stageplot:** built-in instrument and stage element presets ([#241](https://github.com/sj-tech-sweden/stagewire/issues/241)) ([#244](https://github.com/sj-tech-sweden/stagewire/issues/244)) ([0e4dc62](https://github.com/sj-tech-sweden/stagewire/commit/0e4dc6220cc1eb0e0cca6f999799d8c19cb1b853))

## [1.16.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.15.0...stagewire-v1.16.0) (2026-12-05)


### Features

* **audio:** 3D speaker level map and room modes for jobs and venue base rigs ([#239](https://github.com/sj-tech-sweden/stagewire/issues/239)) ([4c13588](https://github.com/sj-tech-sweden/stagewire/commit/4c13588ba363a4249f5ea01be2b6195145f131bf))
* **micplan:** Plan/Show split with collapsible sections ([eec6dc4](https://github.com/sj-tech-sweden/stagewire/commit/eec6dc460f4acf24144fc54534496c388fcdbe6d))


### Bug Fixes

* **micplan:** re-read full plan when the utility select opens ([0618ad3](https://github.com/sj-tech-sweden/stagewire/commit/0618ad3e7b5cb5136d3259a0dc2bd402f956e544))

## [1.15.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.14.0...stagewire-v1.15.0) (2026-12-04)


### Features

* **maps:** outlet inspector on the venue map; crew map follows frame changes ([9a55243](https://github.com/sj-tech-sweden/stagewire/commit/9a552433199c95daca8dac63d9b5ee2fabdf84fe))
* **presets:** fade between person presets on a cue change ([a5a625d](https://github.com/sj-tech-sweden/stagewire/commit/a5a625d2b2f8e9fc31a0d9c33ad93d6f2d4eccbb))
* **presets:** fade between person presets on a cue change ([9e17a9b](https://github.com/sj-tech-sweden/stagewire/commit/9e17a9bb8b5b554446d7d44e85aafb95acc22f59))
* Update from Stockwire fills empty size, weight and power on existing devices ([f0806fb](https://github.com/sj-tech-sweden/stagewire/commit/f0806fbc196c280ce868b7cc09de8f5a5e28d0c3))


### Bug Fixes

* import decimal helper relatively so e2e unit specs can load workspace.js ([b251f93](https://github.com/sj-tech-sweden/stagewire/commit/b251f93ced8efe5a40c75e5291b0fe4809c9df9e))
* **maps:** refit the job map when the inspector opens, use Stockwire footprints, sync and report venue-map edits ([37288eb](https://github.com/sj-tech-sweden/stagewire/commit/37288ebdaac8ca42117dcce82a754c8170c2ccfd))
* **maps:** save and sync venue-map edits, outlet inspector, duplicate objects, crew map follows frame ([948a372](https://github.com/sj-tech-sweden/stagewire/commit/948a3725293e1bd25be7fcff2087e8dc7da3e9a6))
* **presets:** expose Link protocol so fade gating is not always disabled ([f4776e8](https://github.com/sj-tech-sweden/stagewire/commit/f4776e8d0982d8524e1ebfa90b8a53d0e2393873))
* **presets:** shorten over-long test lines so ruff passes in CI ([0d10cb6](https://github.com/sj-tech-sweden/stagewire/commit/0d10cb6f6b2a307c8e64cf3293c6cebf340194be))
* read Stockwire sizes, weight and power written with a decimal comma ([35aaf26](https://github.com/sj-tech-sweden/stagewire/commit/35aaf26148c27ad5f33fb5b2509d3d67ff214f32))
* **venue:** save outlets moved on the venue map and sync outlets live; add duplicate for map objects ([809513c](https://github.com/sj-tech-sweden/stagewire/commit/809513c9b7cc4a6dd270f29a7ce68663bf0a2333))


### Other

* **deps:** update dependency konva to v10.13.0 ([9875c7b](https://github.com/sj-tech-sweden/stagewire/commit/9875c7b83a91336ab958b95704351e46593125cc))
* **deps:** update dependency konva to v10.13.0 ([68aed46](https://github.com/sj-tech-sweden/stagewire/commit/68aed4662846607d232b0288569863ca25bf547b))
* **link:** make fade prototype console-agnostic (GLD EQ + clamping) ([48ac706](https://github.com/sj-tech-sweden/stagewire/commit/48ac7063e8a99b3a38bfe54b4a47b24c7557fba3))
* wait for the realtime socket and give the crew map a placed device ([dd7af1b](https://github.com/sj-tech-sweden/stagewire/commit/dd7af1baf7aa24aa2d57fb5ab3fc267a38ce5d7e))

## [1.14.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.13.1...stagewire-v1.14.0) (2026-12-04)


### Features

* **backend:** support stagebox target preferences in soft-patch connect ([c03d74a](https://github.com/sj-tech-sweden/stagewire/commit/c03d74a15c23d0c6da604d8431922464a57473f2))
* **console:** choose which channels feed each bus and which buses feed a matrix ([#232](https://github.com/sj-tech-sweden/stagewire/issues/232)) ([f6156d2](https://github.com/sj-tech-sweden/stagewire/commit/f6156d2ccd74f4a0742f8ea0bda478e429d16174))
* **link:** link and unlink stereo pairs from Stagewire, with an optional copy when unlinking (protocol 10) ([93c6384](https://github.com/sj-tech-sweden/stagewire/commit/93c6384121564903795f9a62f3a051c60cfd2f52))
* **link:** link and unlink stereo pairs from Stagewire, with an optional settings copy (protocol 10) ([c52f1e9](https://github.com/sj-tech-sweden/stagewire/commit/c52f1e9719cfae70c214167a90d6ca2c914c36d3))
* **micplan:** calculate how many mics a show needs ([#230](https://github.com/sj-tech-sweden/stagewire/issues/230)) ([9dbb2b8](https://github.com/sj-tech-sweden/stagewire/commit/9dbb2b81a1c1e69914cb9fa94a2ed117681770b8))
* **micplan:** mic preferences (a person's mic, and the best mics) ([8e6b0d3](https://github.com/sj-tech-sweden/stagewire/commit/8e6b0d3de737bfd904623705763f4951ad23c406))
* single venue stage, stage stairs, rulers/measure tools, coordinate editing, bench ([#229](https://github.com/sj-tech-sweden/stagewire/issues/229)) ([d51aa92](https://github.com/sj-tech-sweden/stagewire/commit/d51aa928ad25c2560685bb2f6ad0f89a20ff5e10))
* **sync:** tell users when a change needs a new send to the utility ([aadb27d](https://github.com/sj-tech-sweden/stagewire/commit/aadb27d41b445f24136566863d2007460d45ad58))
* **sync:** tell users when a change needs a new send to the utility, and document Link/Ontime versions ([1469da9](https://github.com/sj-tech-sweden/stagewire/commit/1469da97ca1e5d1c88be36e1a452588ba18aa5a0))
* **web:** add stagebox link target preferences to console panel ([9ef5a15](https://github.com/sj-tech-sweden/stagewire/commit/9ef5a153873e24b36619300de3250850f70b6fa7))
* **web:** add Stagewire Link download link to sync utilities page ([d502486](https://github.com/sj-tech-sweden/stagewire/commit/d502486d008428d8a49186acf412ed4cbcfa26dd))
* **web:** add Stagewire Link download link to the link page ([b743265](https://github.com/sj-tech-sweden/stagewire/commit/b743265f18cbff1e9ad97bdd6d96dca26b2de462))
* **web:** mic stagebox preference picker in console panel ([18833be](https://github.com/sj-tech-sweden/stagewire/commit/18833be27e55c2e23584d4304aa9687e3104d38c))


### Bug Fixes

* **link:** copy the primary's settings to the secondary when unlinking, not when linking ([545c342](https://github.com/sj-tech-sweden/stagewire/commit/545c34278fddce4287f9bbf9fa4bbbfbcd466ce1))
* **micplan:** finish mic preferences (issue [#207](https://github.com/sj-tech-sweden/stagewire/issues/207)) on a sound footing ([67cba5d](https://github.com/sj-tech-sweden/stagewire/commit/67cba5d36298d345137f61fdf8d9a4deb6e6cb97))
* **web:** keep the mic preference label free of the icon's ligature text ([fbb4a5b](https://github.com/sj-tech-sweden/stagewire/commit/fbb4a5b63447d0a97c2e95aa008538f57724e87a))
* **web:** show edit and delete buttons on phone device list ([160aa83](https://github.com/sj-tech-sweden/stagewire/commit/160aa833021aa51f4ca5ec2c3070e590bc94852f))
* **web:** show edit and delete buttons on phone device list ([#225](https://github.com/sj-tech-sweden/stagewire/issues/225)) ([301cd87](https://github.com/sj-tech-sweden/stagewire/commit/301cd872e6e9346880027e342681ff1c9a76072e))
* **ws:** do not hold a database connection for as long as a websocket is open ([#228](https://github.com/sj-tech-sweden/stagewire/issues/228)) ([d227325](https://github.com/sj-tech-sweden/stagewire/commit/d227325635648198adc499a8589dab36abf0c694))


### Other

* run the test database in WAL mode and settle websocket tests before they exit ([b923b01](https://github.com/sj-tech-sweden/stagewire/commit/b923b01e3162fe557e35133e2fc6586fcceda40b))

## [1.13.1](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.13.0...stagewire-v1.13.1) (2026-12-03)


### Bug Fixes

* **micplan:** repopulate the rundown picker from Ontime when the saved rundown is gone ([9d6b64e](https://github.com/sj-tech-sweden/stagewire/commit/9d6b64ec8391cc4eafa9a29f16e6f5f37008b2c1))
* **micplan:** repopulate the rundown picker from Ontime when the saved rundown is gone (protocol 9) ([0f3e0f4](https://github.com/sj-tech-sweden/stagewire/commit/0f3e0f4ece1ce9a59e14f3fee79cb3b944148507))


### Other

* **deps:** update astral-sh/setup-uv action to v10.4.2 ([f716750](https://github.com/sj-tech-sweden/stagewire/commit/f716750530b87c213e876b1be5e49a897748f149))
* **deps:** update astral-sh/setup-uv action to v10.4.2 ([833d079](https://github.com/sj-tech-sweden/stagewire/commit/833d079e08cd5d225b035adb988ec7ee13f263d5))

## [1.13.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.12.1...stagewire-v1.13.0) (2026-12-03)


### Features

* **link:** connection diagnostics, settings-page restart, remote restart from Stagewire ([#213](https://github.com/sj-tech-sweden/stagewire/issues/213)) ([fac5e0d](https://github.com/sj-tech-sweden/stagewire/commit/fac5e0dd9f8f88fe003b9479497bf8f335d94345))
* **link:** mixer-agnostic Link, read capabilities from Mixing Station (protocol 8) ([ede6451](https://github.com/sj-tech-sweden/stagewire/commit/ede64514f38e6350c3668c173a57ed690826020f))
* **link:** read mixer capabilities from Mixing Station instead of assuming a GLD (protocol 8) ([4900dda](https://github.com/sj-tech-sweden/stagewire/commit/4900dda426b50cc7e4c7451e750347e9a512f443))
* **link:** switch a Qu/CQ input source from Stagewire's cabling ([59df3c8](https://github.com/sj-tech-sweden/stagewire/commit/59df3c8632d0f5146fbd4a42a3fb18f8ddaf06e3))
* **link:** switch a source-switch mixer's input source from Stagewire's cabling ([e818355](https://github.com/sj-tech-sweden/stagewire/commit/e818355f9a31a7092c9f0cc3a07e38f147b0b1fe))


### Bug Fixes

* **console:** create inputs, stereo strips and buses when importing a fixed-routing mixer ([#212](https://github.com/sj-tech-sweden/stagewire/issues/212)) ([9672b4d](https://github.com/sj-tech-sweden/stagewire/commit/9672b4d29bffed98386479f3ce7e655bf57ad7e7))
* **link:** classify patching by numbered sockets, not label text ([d356e4e](https://github.com/sj-tech-sweden/stagewire/commit/d356e4eebadf72f251f8ef8c6e1f5daeaf10cf63))
* **link:** write the patch before 48V so 48V lands on the new socket ([1dacf8f](https://github.com/sj-tech-sweden/stagewire/commit/1dacf8ff6097d206814b8c2afdbcc3cad45f444d))


### Other

* add the e2e fake Links to the Link protocol bump checklist ([6c9d269](https://github.com/sj-tech-sweden/stagewire/commit/6c9d26971e46a4371ffde7991edd6aaa3b147b97))
* **deps:** update dependency axios to v1.22.0 ([#208](https://github.com/sj-tech-sweden/stagewire/issues/208)) ([d905d43](https://github.com/sj-tech-sweden/stagewire/commit/d905d43732c1978ff6500f11ec6b8034e4c3436c))
* **deps:** update frontend dependencies ([#214](https://github.com/sj-tech-sweden/stagewire/issues/214)) ([e2f52e2](https://github.com/sj-tech-sweden/stagewire/commit/e2f52e2308ceaafc9fe8b9f473356c6bddc6eccf))
* **e2e:** keep the mic-plan fake Link on the current protocol (8) ([56b24d8](https://github.com/sj-tech-sweden/stagewire/commit/56b24d85bf2c92c78a8715fe149a25be07fe6f93))

## [1.12.1](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.12.0...stagewire-v1.12.1) (2026-12-02)


### Bug Fixes

* **link:** open the real settings URL and reuse a running settings page ([#204](https://github.com/sj-tech-sweden/stagewire/issues/204)) ([ac34f23](https://github.com/sj-tech-sweden/stagewire/commit/ac34f2325c7e91e964a8ca57342f67354b21b65e))
* **link:** skip the executable-bit packaging test on Windows ([#203](https://github.com/sj-tech-sweden/stagewire/issues/203)) ([0b29a0b](https://github.com/sj-tech-sweden/stagewire/commit/0b29a0b49cd47e3e4983bb0a95eb8558f0829738))

## [1.12.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.11.0...stagewire-v1.12.0) (2026-12-02)


### Features

* **link:** ship macOS as a zipped .app and Linux as a .tar.gz ([#201](https://github.com/sj-tech-sweden/stagewire/issues/201)) ([4e764df](https://github.com/sj-tech-sweden/stagewire/commit/4e764df738c8e7de1b527d0eab2e31b759383bb0))

## [1.11.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.10.1...stagewire-v1.11.0) (2026-12-02)


### Features

* **crew:** read-only mic plan tab under Sound ([#196](https://github.com/sj-tech-sweden/stagewire/issues/196)) ([704b039](https://github.com/sj-tech-sweden/stagewire/commit/704b0392dc2a03472090b1c386ae4e2ae7ceb233))
* **dsnake:** chain resolver, topology validation and chain view ([#197](https://github.com/sj-tech-sweden/stagewire/issues/197)) ([2a8009a](https://github.com/sj-tech-sweden/stagewire/commit/2a8009a88e37e996b05259dabc66b25e556e6a13))
* **micplan:** live per-song mic names on the console, applied locally by Link ([#187](https://github.com/sj-tech-sweden/stagewire/issues/187)) ([ec1ed7e](https://github.com/sj-tech-sweden/stagewire/commit/ec1ed7ee18c375c7047468a2e159df3f8e5d6b42))
* **micplan:** Ontime-driven mic plan with a Link ontime plugin ([#184](https://github.com/sj-tech-sweden/stagewire/issues/184)) ([691a782](https://github.com/sj-tech-sweden/stagewire/commit/691a78220b09098a76c38eb27f82aa7dfff42080))
* **micplan:** person presets that follow the singer, with a common baseline and an editor ([#191](https://github.com/sj-tech-sweden/stagewire/issues/191)) ([ceb26ea](https://github.com/sj-tech-sweden/stagewire/commit/ceb26ea82ba96e1b33b6055e7ce074ac648472f9))
* Stagewire Link sync utilities and Mixing Station integration ([#177](https://github.com/sj-tech-sweden/stagewire/issues/177)) ([bd62031](https://github.com/sj-tech-sweden/stagewire/commit/bd620310797b5de6d33dd6cef5f2d6d81bc4ae9c))
* **video:** production video domain and Stagewire Link integration ([#181](https://github.com/sj-tech-sweden/stagewire/issues/181)) ([833bef9](https://github.com/sj-tech-sweden/stagewire/commit/833bef9cfeb8303309258ddd87db5a35f8c6bbb6))


### Bug Fixes

* **stockwire:** only remove requirements the sync created ([#175](https://github.com/sj-tech-sweden/stagewire/issues/175)) ([9f28c55](https://github.com/sj-tech-sweden/stagewire/commit/9f28c55cf52d797058d39140b47258c0b9177d2f))
* **web:** don't redirect the crew share view to login on a stale session ([#171](https://github.com/sj-tech-sweden/stagewire/issues/171)) ([f795d17](https://github.com/sj-tech-sweden/stagewire/commit/f795d172ee43f10730040451d170328cf37cd93e))
* **web:** wire bus devices one per soft-patch output and allow manual override ([#174](https://github.com/sj-tech-sweden/stagewire/issues/174)) ([7eb6e32](https://github.com/sj-tech-sweden/stagewire/commit/7eb6e3235fa337e726e5edfbc9905b7b33983ea6))


### Other

* **deps:** update astral-sh/setup-uv action to v10.4.1 ([#189](https://github.com/sj-tech-sweden/stagewire/issues/189)) ([9ec4a72](https://github.com/sj-tech-sweden/stagewire/commit/9ec4a7210cfe04a6e7ce3b1a717b866bb751e2b7))
* **deps:** update dependency @playwright/test to v1.65.2 ([#190](https://github.com/sj-tech-sweden/stagewire/issues/190)) ([296edc5](https://github.com/sj-tech-sweden/stagewire/commit/296edc585fd2d3d163aba8fbd58ac8e513ba1aeb))
* **deps:** update dependency eslint to v10.16.0 ([#172](https://github.com/sj-tech-sweden/stagewire/issues/172)) ([6e7b338](https://github.com/sj-tech-sweden/stagewire/commit/6e7b338d13b18aec6c673f3ca284f4ff4c97f482))
* **deps:** update dependency eslint-plugin-vue to v10.13.0 ([#178](https://github.com/sj-tech-sweden/stagewire/issues/178)) ([a7b1174](https://github.com/sj-tech-sweden/stagewire/commit/a7b1174e3a6228431e7fd952372a82fed7f85721))
* **deps:** update dependency globals to v17.15.0 ([#188](https://github.com/sj-tech-sweden/stagewire/issues/188)) ([cc99351](https://github.com/sj-tech-sweden/stagewire/commit/cc99351fc7d5b05d14252e50dc41864058dfe63c))
* **deps:** update dependency python to 3.15 ([#179](https://github.com/sj-tech-sweden/stagewire/issues/179)) ([0a81129](https://github.com/sj-tech-sweden/stagewire/commit/0a81129f85f1516f6f5497cb88c2586f9e8fede2))
* **deps:** update dependency vue-eslint-parser to v10.5.1 ([#186](https://github.com/sj-tech-sweden/stagewire/issues/186)) ([c4173a4](https://github.com/sj-tech-sweden/stagewire/commit/c4173a4198dd2fd858c6e783a3f847afffd2a7ac))
* **deps:** update dependency vue-i18n to v11.4.24 ([#168](https://github.com/sj-tech-sweden/stagewire/issues/168)) ([739990c](https://github.com/sj-tech-sweden/stagewire/commit/739990ce01396761018e1a02287e2263f9b78534))
* **deps:** update dependency vue-router to v5.6.1 ([#200](https://github.com/sj-tech-sweden/stagewire/issues/200)) ([9dac7ab](https://github.com/sj-tech-sweden/stagewire/commit/9dac7ab19d5f547ae2bc8917f5c03bd6e3e5cbf4))
* **deps:** update frontend dependencies ([#170](https://github.com/sj-tech-sweden/stagewire/issues/170)) ([100ceb0](https://github.com/sj-tech-sweden/stagewire/commit/100ceb0efdf085e00f0e901124fc74aab75775a7))
* **deps:** update frontend dependencies ([#180](https://github.com/sj-tech-sweden/stagewire/issues/180)) ([d614aff](https://github.com/sj-tech-sweden/stagewire/commit/d614aff7e28a06ff5895eaabb86e151cec01cd5f))
* **deps:** update frontend dependencies ([#192](https://github.com/sj-tech-sweden/stagewire/issues/192)) ([6c95205](https://github.com/sj-tech-sweden/stagewire/commit/6c952058fe35ad4598af910b8b8562e544831be0))
* this has only been run against Mixing Station Desktop in offline mode with a GLD model, never a ([ceb26ea](https://github.com/sj-tech-sweden/stagewire/commit/ceb26ea82ba96e1b33b6055e7ce074ac648472f9))

## [1.10.1](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.10.0...stagewire-v1.10.1) (2026-11-24)


### Bug Fixes

* **graph:** sync chain hops to native gear with no legacy ref ([#164](https://github.com/sj-tech-sweden/stagewire/issues/164)) ([a9665e4](https://github.com/sj-tech-sweden/stagewire/commit/a9665e4794521391d3f76607b642a9d59b84a040))
* **web:** responsive job header on tablet and phone widths ([#166](https://github.com/sj-tech-sweden/stagewire/issues/166)) ([d9ec6ce](https://github.com/sj-tech-sweden/stagewire/commit/d9ec6ce5b55081c3ab6f13b26d7b431f43ac34a1))
* **web:** show the soft-patched stagebox in the flow even if its chain edge is missing ([#163](https://github.com/sj-tech-sweden/stagewire/issues/163)) ([b816383](https://github.com/sj-tech-sweden/stagewire/commit/b816383f58e538f5f28a1c1e19a23bf7ff023f13))


### Other

* **deps:** update frontend dependencies ([#167](https://github.com/sj-tech-sweden/stagewire/issues/167)) ([92bd3f4](https://github.com/sj-tech-sweden/stagewire/commit/92bd3f47a6dfbc5d664b3722946779f0cb40c46f))

## [1.10.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.9.0...stagewire-v1.10.0) (2026-11-23)


### Features

* **web:** channel cards instead of a cramped table on tablets ([#162](https://github.com/sj-tech-sweden/stagewire/issues/162)) ([4f4e25b](https://github.com/sj-tech-sweden/stagewire/commit/4f4e25b98c469685796bb26fb47afb7fae95abbf))


### Bug Fixes

* **web:** bus signal flow order and Edit patch button ([#161](https://github.com/sj-tech-sweden/stagewire/issues/161)) ([2f79d54](https://github.com/sj-tech-sweden/stagewire/commit/2f79d545a18ec3d4bded3cda1e1111b8d4f466c3))


### Other

* **config:** migrate config .github/renovate.json ([#153](https://github.com/sj-tech-sweden/stagewire/issues/153)) ([eca056e](https://github.com/sj-tech-sweden/stagewire/commit/eca056e2820370d008e48b3b5b44e21ec170ab53))
* **deps:** update astral-sh/setup-uv action to v10.4.0 ([#158](https://github.com/sj-tech-sweden/stagewire/issues/158)) ([c245d3c](https://github.com/sj-tech-sweden/stagewire/commit/c245d3c4633b286b4b09b673bad7494ddc11149d))
* **deps:** update dependency dompurify to v3.5.0 ([#160](https://github.com/sj-tech-sweden/stagewire/issues/160)) ([638afdc](https://github.com/sj-tech-sweden/stagewire/commit/638afdc7dfc5fb66feb5339110762a1189473cd9))
* **deps:** update dependency quasar to v2.35.6 ([#159](https://github.com/sj-tech-sweden/stagewire/issues/159)) ([55c9bde](https://github.com/sj-tech-sweden/stagewire/commit/55c9bde64b8fcdbdb4389bf68aa77b445010f21f))
* **deps:** update dependency vue-i18n to v11.4.23 ([#154](https://github.com/sj-tech-sweden/stagewire/issues/154)) ([dfd6cf5](https://github.com/sj-tech-sweden/stagewire/commit/dfd6cf56475eac52388aed00d54446244a3b5717))
* **deps:** update frontend dependencies ([#156](https://github.com/sj-tech-sweden/stagewire/issues/156)) ([88586a8](https://github.com/sj-tech-sweden/stagewire/commit/88586a8e19e9fb4f2ab9e49c562e55dc6c6aaceb))
* **deps:** update postgres docker tag to v19 ([#157](https://github.com/sj-tech-sweden/stagewire/issues/157)) ([ff9d15f](https://github.com/sj-tech-sweden/stagewire/commit/ff9d15fddeea889686657bf34290d86c4526c46e))

## [1.9.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.8.0...stagewire-v1.9.0) (2026-11-18)


### Features

* **console:** patch an LCR bus one side at a time (L, R, C) ([#148](https://github.com/sj-tech-sweden/stagewire/issues/148)) ([ad4d4c4](https://github.com/sj-tech-sweden/stagewire/commit/ad4d4c49a3d605081f086befd4a0301bf4f4cb7d))
* **console:** stereo bus left/right routing, names in the socket grid, fix silent input links ([#147](https://github.com/sj-tech-sweden/stagewire/issues/147)) ([29a81af](https://github.com/sj-tech-sweden/stagewire/commit/29a81afe7883e2e4c7103fc93a0ae717ce9a2477))
* **share:** read-only sound, lights and video sheets in the crew view ([#150](https://github.com/sj-tech-sweden/stagewire/issues/150)) ([41f520b](https://github.com/sj-tech-sweden/stagewire/commit/41f520bf7006b6dd8f012b6fa3b756abc2b646dc))


### Bug Fixes

* **console:** LCR bus sockets are ordered L, C, R ([#152](https://github.com/sj-tech-sweden/stagewire/issues/152)) ([913323f](https://github.com/sj-tech-sweden/stagewire/commit/913323fcf36412436140b1e3c39f40f925039f57))
* **web:** no plug-in or connector pickers for passive devices in the rigging loads ([#151](https://github.com/sj-tech-sweden/stagewire/issues/151)) ([0c59742](https://github.com/sj-tech-sweden/stagewire/commit/0c59742117dee6fc6399517f82575ff9797da8d2))

## [1.8.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.7.0...stagewire-v1.8.0) (2026-11-18)


### Features

* **graph,web:** connect a stagebox to another stagebox over dSnake/Dante ([#142](https://github.com/sj-tech-sweden/stagewire/issues/142)) ([6b1b3d2](https://github.com/sj-tech-sweden/stagewire/commit/6b1b3d25d90dd1a06efc03291c5d8b848da2ed63))
* Stockwire fixture power import and console dialogs that fit long lists ([#143](https://github.com/sj-tech-sweden/stagewire/issues/143)) ([5146f2a](https://github.com/sj-tech-sweden/stagewire/commit/5146f2af580d21fa7fa2acf82277060089f45d89))


### Bug Fixes

* **web:** let the console's input list and soft patch grow with the page ([#144](https://github.com/sj-tech-sweden/stagewire/issues/144)) ([044e649](https://github.com/sj-tech-sweden/stagewire/commit/044e64918c7138b85ced0b286d1e407581ef6bef))

## [1.7.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.6.2...stagewire-v1.7.0) (2026-11-18)


### Features

* **audio:** digital stagebox soft-patch (Phases A–E) + Dante/network patch ([#140](https://github.com/sj-tech-sweden/stagewire/issues/140)) ([eaf2371](https://github.com/sj-tech-sweden/stagewire/commit/eaf2371de1fa89e810d221457b2a1566c91a5f2d))

## [1.6.2](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.6.1...stagewire-v1.6.2) (2026-11-17)


### Bug Fixes

* **audio:** include catalog-imported devices as soft-patch targets ([#137](https://github.com/sj-tech-sweden/stagewire/issues/137)) ([6c39d17](https://github.com/sj-tech-sweden/stagewire/commit/6c39d17301eb32551cf21933c772d46a10d7453b))

## [1.6.1](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.6.0...stagewire-v1.6.1) (2026-11-17)


### Bug Fixes

* **web:** render event dates as fixed YYYY-MM-DD HH:mm and surface the date immediately in the picker ([#135](https://github.com/sj-tech-sweden/stagewire/issues/135)) ([2aaa264](https://github.com/sj-tech-sweden/stagewire/commit/2aaa264e2fe22745e4eee63f48392f2113f596ff))

## [1.6.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.5.0...stagewire-v1.6.0) (2026-11-17)


### Features

* **audio:** expand bus & output model with color, notes, tap points, talkback presets ([#106](https://github.com/sj-tech-sweden/stagewire/issues/106)) ([094d172](https://github.com/sj-tech-sweden/stagewire/commit/094d172fc0c3ff73ce3d7ef538e1a538f6ff400c))
* **console:** move inputs into console as a tab, add bulk bus add + bus chain editor ([#124](https://github.com/sj-tech-sweden/stagewire/issues/124)) ([8c23f80](https://github.com/sj-tech-sweden/stagewire/commit/8c23f806d73fb12c67ea05a24d9b4de5a4b255e6))
* **notes:** render notes as markdown with a reusable read-more display ([#109](https://github.com/sj-tech-sweden/stagewire/issues/109)) ([27ebef2](https://github.com/sj-tech-sweden/stagewire/commit/27ebef20568e2f3368b8e19c54779873b666237d))
* **realtime:** backfill publish on mutations for lighting, rigging, stockwire ([#116](https://github.com/sj-tech-sweden/stagewire/issues/116)) ([#122](https://github.com/sj-tech-sweden/stagewire/issues/122)) ([d8bab87](https://github.com/sj-tech-sweden/stagewire/commit/d8bab87e8d955538292b95be3151878dba13906d))
* **video:** bulk add and switcher selection for video lists ([#131](https://github.com/sj-tech-sweden/stagewire/issues/131)) ([0c8fa96](https://github.com/sj-tech-sweden/stagewire/commit/0c8fa961809c3bf7cb5457949418686316ae0a27))
* **ws:** cross-worker realtime fan-out via Valkey pub/sub (closes [#114](https://github.com/sj-tech-sweden/stagewire/issues/114)) ([#119](https://github.com/sj-tech-sweden/stagewire/issues/119)) ([bbefb4e](https://github.com/sj-tech-sweden/stagewire/commit/bbefb4e29e3c08ff027007c6d10513fc3f8d4899))


### Bug Fixes

* **console/realtime:** make console + list/channel/device views event-driven ([#115](https://github.com/sj-tech-sweden/stagewire/issues/115)) ([#121](https://github.com/sj-tech-sweden/stagewire/issues/121)) ([98436d5](https://github.com/sj-tech-sweden/stagewire/commit/98436d594f1483d49421ef3b7aa414529e21905d))
* **console:** include all non-power ports as soft-patch targets ([#105](https://github.com/sj-tech-sweden/stagewire/issues/105)) ([733daa6](https://github.com/sj-tech-sweden/stagewire/commit/733daa6c150c6565177b9462085fae0861dbf051))
* **renovate:** remove invalid 'uv' matchManager ([#127](https://github.com/sj-tech-sweden/stagewire/issues/127)) ([57dd124](https://github.com/sj-tech-sweden/stagewire/commit/57dd124aeb4c98baf5d8ebfd9c37b8b27d609628))
* **renovate:** use valid backend manager names (pep621, uv) instead of pyproject ([#123](https://github.com/sj-tech-sweden/stagewire/issues/123)) ([fee5e8a](https://github.com/sj-tech-sweden/stagewire/commit/fee5e8a0504b84d0effd8970353f7b69ba1be61f))
* **ws:** align job/venue WebSocket auth with REST (require existing, active account) ([#117](https://github.com/sj-tech-sweden/stagewire/issues/117)) ([d0a7cc0](https://github.com/sj-tech-sweden/stagewire/commit/d0a7cc003483aaddfab217db763cc44aff3f731b))


### Other

* **AGENTS:** add realtime-sync directive ([#112](https://github.com/sj-tech-sweden/stagewire/issues/112)) ([a444e1e](https://github.com/sj-tech-sweden/stagewire/commit/a444e1ed5128bf33aba15070555ae206b7fadce4))
* **AGENTS:** update realtime fan-out note — Valkey pub/sub bridge now implemented ([#114](https://github.com/sj-tech-sweden/stagewire/issues/114)) ([#120](https://github.com/sj-tech-sweden/stagewire/issues/120)) ([2115356](https://github.com/sj-tech-sweden/stagewire/commit/2115356d8a53a082e5d6cd023f4a1ab27cc4dfd3))
* **deps:** update dependency marked to v18.2.1 ([#128](https://github.com/sj-tech-sweden/stagewire/issues/128)) ([21ddbf6](https://github.com/sj-tech-sweden/stagewire/commit/21ddbf6b4f86e6fa3b36fbf37e6ace50be48371b))
* **deps:** update dependency vue-i18n to v11.4.21 ([#132](https://github.com/sj-tech-sweden/stagewire/issues/132)) ([ce6015b](https://github.com/sj-tech-sweden/stagewire/commit/ce6015b6d96a271bff7a056904aeb95f9de719c8))
* **deps:** update frontend dependencies ([#134](https://github.com/sj-tech-sweden/stagewire/issues/134)) ([1b060c3](https://github.com/sj-tech-sweden/stagewire/commit/1b060c3ea04214d5c32dce6a02f549ecee03b42c))
* **release:** dependency triggers + Dependencies/Other changelog sections ([#133](https://github.com/sj-tech-sweden/stagewire/issues/133)) ([eaab828](https://github.com/sj-tech-sweden/stagewire/commit/eaab8283fd9b2522de370092c10190962384635d))

## [1.5.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.4.1...stagewire-v1.5.0) (2026-11-15)


### Features

* **console:** fixed_buses for simple/fixed-aux consoles (Qu-16, ...) ([#104](https://github.com/sj-tech-sweden/stagewire/issues/104)) ([8a96b7b](https://github.com/sj-tech-sweden/stagewire/commit/8a96b7b5e4f0ac69d0a038cb16ebe913db0ec670))
* **web:** keep users signed in via proactive refresh and httpOnly cookie ([#101](https://github.com/sj-tech-sweden/stagewire/issues/101)) ([78f47b1](https://github.com/sj-tech-sweden/stagewire/commit/78f47b155a0fa0bddc47b521656e9fcad06e0ff7))


### Bug Fixes

* **saml:** make SAML SSO login work end-to-end ([#102](https://github.com/sj-tech-sweden/stagewire/issues/102)) ([67ba177](https://github.com/sj-tech-sweden/stagewire/commit/67ba177fbb861f04db79ae3447415c52c4b4fbfd))

## [1.4.1](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.4.0...stagewire-v1.4.1) (2026-11-14)


### Bug Fixes

* **stockwire:** fix sync 500, deeplink white page, and rental dates ([#98](https://github.com/sj-tech-sweden/stagewire/issues/98)) ([b612d68](https://github.com/sj-tech-sweden/stagewire/commit/b612d68291adab1c1de286ecc4811352ca0f802d))

## [1.4.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.3.0...stagewire-v1.4.0) (2026-11-14)


### Features

* **web:** adaptive tables with column chooser, resizing and floating headers ([#87](https://github.com/sj-tech-sweden/stagewire/issues/87)) ([be8f957](https://github.com/sj-tech-sweden/stagewire/commit/be8f9571042a5dd0a78a39e2bf60ee7611bf28fe))
* **web:** inspector only takes room while something is selected, and can be closed ([#88](https://github.com/sj-tech-sweden/stagewire/issues/88)) ([3386cbb](https://github.com/sj-tech-sweden/stagewire/commit/3386cbb50de06ee72516fe941e76ccf225df1fd1))

## [1.3.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.2.0...stagewire-v1.3.0) (2026-11-13)


### Features

* digital console support (bus pools, soft patch, history, console setup sheet) ([#85](https://github.com/sj-tech-sweden/stagewire/issues/85)) ([11ea5ed](https://github.com/sj-tech-sweden/stagewire/commit/11ea5edbf3a879517ee24fd437ec60354d13fa32))
* NetBox IPAM/DCIM integration (jobs + venue base rig parity) ([#83](https://github.com/sj-tech-sweden/stagewire/issues/83)) ([c906af4](https://github.com/sj-tech-sweden/stagewire/commit/c906af4da1d59b40c76f033d1046eb9e64fc6836))


### Bug Fixes

* **web:** follow changes made in other browsers (console panel, job header, undo state) ([#86](https://github.com/sj-tech-sweden/stagewire/issues/86)) ([13fdfec](https://github.com/sj-tech-sweden/stagewire/commit/13fdfec23a2424c3dfc09c050992ebd45b14c45d))

## [1.2.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.1.0...stagewire-v1.2.0) (2026-11-12)


### Features

* **venues:** venues as template jobs — unify Standard Base Rig with job workspace ([#70](https://github.com/sj-tech-sweden/stagewire/issues/70)) ([3d19061](https://github.com/sj-tech-sweden/stagewire/commit/3d19061a78ab2e4e2a01893771eb0c55d2a46505))
* **web:** add Network & Control panel to inspector for AVL devices ([#74](https://github.com/sj-tech-sweden/stagewire/issues/74)) ([26015fc](https://github.com/sj-tech-sweden/stagewire/commit/26015fc8970eb132f61f53b93d1b88967aa66b10))
* **web:** hide all stockwire-rental UI when the integration is disabled ([#73](https://github.com/sj-tech-sweden/stagewire/issues/73)) ([b4a6b3e](https://github.com/sj-tech-sweden/stagewire/commit/b4a6b3ea95be779168a74f8c8e4bf2e063cfdf91))

## [1.1.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v1.0.0...stagewire-v1.1.0) (2026-11-03)


### Features

* **audio:** integrate Wireless Workbench frequency import and export ([cbf6fad](https://github.com/sj-tech-sweden/stagewire/commit/cbf6fad7034328471b29166c361774dc073adc3f))
* **audio:** Wireless Workbench frequency import & export ([fc189cd](https://github.com/sj-tech-sweden/stagewire/commit/fc189cd27b10c5f5a471b3d29cefbe6841f53b1c))
* **jobs:** prefill rental dates from event date and use date pickers ([423bceb](https://github.com/sj-tech-sweden/stagewire/commit/423bceb586de9ee4572e7bf2357de30c1bf21838))
* **stockwire:** make catalog search date-ranged ([10e33a7](https://github.com/sj-tech-sweden/stagewire/commit/10e33a79b9d28bddeae13a90855b15c5f73119fe))
* **stockwire:** show product availability for the job ([bffa9d3](https://github.com/sj-tech-sweden/stagewire/commit/bffa9d36fbcecbd3c6f74a558ba0dfb87313cb7c))
* **stockwire:** show product availability for the job ([145a2dc](https://github.com/sj-tech-sweden/stagewire/commit/145a2dcd33b1c3eda266b6741dbb5c168a8c0a85))
* **wwb:** manual channel mapping UI and round-trip .shw export ([c326d1a](https://github.com/sj-tech-sweden/stagewire/commit/c326d1a51f62d15884764461949ee197d411b914))


### Bug Fixes

* **ci:** address ruff format and e2e failures on the merged workbench branch ([dc67e98](https://github.com/sj-tech-sweden/stagewire/commit/dc67e98bfd25a500f284117bc42f5d64a4fb7270))
* **migrations:** use unique revision id for wireless frequency migration ([8084c62](https://github.com/sj-tech-sweden/stagewire/commit/8084c623eb85b64b595ceb4b874ea28516bc2363))
* **stockwire:** parse real availability response shape ([1fd710a](https://github.com/sj-tech-sweden/stagewire/commit/1fd710a5bc60e8a472724a362cd9d4cf0d17ac9f))
* **wwb:** generate from-scratch .shw from a real WWB template; declutter wireless table ([64db1aa](https://github.com/sj-tech-sweden/stagewire/commit/64db1aa8b2c897f9b56797dd502ccf13ce96147c))
* **wwb:** stop double-counting coordinated channels so manual mapping isn't blocked ([2df4b75](https://github.com/sj-tech-sweden/stagewire/commit/2df4b754224e0285c34310aba70bfa3dacf9175d))


### Performance Improvements

* **stockwire:** batch the job-level availability endpoint via products/availability ([34451cd](https://github.com/sj-tech-sweden/stagewire/commit/34451cd0579ba335c9d1135b18b70186beccb71f))
* **stockwire:** fetch catalog availability per page and exclude rentals by default ([8c7f142](https://github.com/sj-tech-sweden/stagewire/commit/8c7f142d48e2b828c2f347f3b4f945f479576820))
* **stockwire:** lazy-load catalog pages and add include-rentals toggle ([caa444e](https://github.com/sj-tech-sweden/stagewire/commit/caa444e017aaba3e08d0287b31d301bc7a129f40))
* **stockwire:** use batch with-availability endpoint for catalog date search ([fa1f0c9](https://github.com/sj-tech-sweden/stagewire/commit/fa1f0c9f60734ee9792ba9d6b3e64d7000266bfe))

## [1.0.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v0.7.0...stagewire-v1.0.0) (2026-11-02)


### ⚠ BREAKING CHANGES

* devices are graph-native and audio_devices is dropped (migration x4y5z6a7b8c9)
* channel lists, channels, outputs and patch points are graph-native and their tables are dropped (migration w3x4y5z6a7b8)
* plot elements are graph-native and stage_plot_elements is dropped (migration v2w3x4y5z6a7)
* fixtures are graph-native and lighting_fixtures is dropped (migration u1v2w3x4y5z6)
* power nodes and feeds are graph-native; power_nodes and power_node_feeds are dropped (migrations s9t0u1v2w3x4, t0u1v2w3x4y5)
* rigging points are graph-native and the rigging_points table is dropped (migrations q7r8s9t0u1v2, r8s9t0u1v2w3)
* drop the legacy DMX universe and step tables (migration p6q7r8s9t0u1); DMX lives only on the graph
* drop the legacy video tables (migration o5p6q7r8s9t0); video lives only on the graph
* the workspace is the job page; remove the old job, devices, patch sheets and stage plot pages

### Features

* channel lists, channels, outputs and patch points are graph-native and their tables are dropped (migration w3x4y5z6a7b8) ([865ba24](https://github.com/sj-tech-sweden/stagewire/commit/865ba24e022d589a54bb377a54d3435203e4c418))
* devices are graph-native and audio_devices is dropped (migration x4y5z6a7b8c9) ([ca9ff6f](https://github.com/sj-tech-sweden/stagewire/commit/ca9ff6f5c354cd86ad558dcded3c0ecbcd0452ed))
* drop the legacy DMX universe and step tables (migration p6q7r8s9t0u1); DMX lives only on the graph ([6b841c6](https://github.com/sj-tech-sweden/stagewire/commit/6b841c6f8c7e6f9d6ba52ddcc96797f17f8400b9))
* drop the legacy video tables (migration o5p6q7r8s9t0); video lives only on the graph ([ec08cb5](https://github.com/sj-tech-sweden/stagewire/commit/ec08cb509d6c422e5cbfa22ca7a5049b7dc887e5))
* fixtures are graph-native and lighting_fixtures is dropped (migration u1v2w3x4y5z6) ([6985e56](https://github.com/sj-tech-sweden/stagewire/commit/6985e56e2b6c91fbc64aa6708532b671a34f412e))
* **graph:** author channel lists, channels, outputs and patch chains through the graph API (M3 backend) ([b95fa6b](https://github.com/sj-tech-sweden/stagewire/commit/b95fa6b1d0f5519115ce9a9f887fded3cce13d80))
* **graph:** backfill audio output chains and video chains ([d77f6d3](https://github.com/sj-tech-sweden/stagewire/commit/d77f6d3556af0b7fe5ceae20fee2c0d5cefcca3e))
* **graph:** console exports read from the graph, with parity tests against the legacy export ([65d191d](https://github.com/sj-tech-sweden/stagewire/commit/65d191d719e03868c8ebf913976ae2e6e4cc0daf))
* **graph:** derive cables and performer names from plot element nodes and link edges ([117a191](https://github.com/sj-tech-sweden/stagewire/commit/117a191aad9772b84631b858f191e4b0538ad2a6))
* **graph:** device specs and port groups mirror both ways; create-device and effective-values endpoints (M4 backend) ([effcd61](https://github.com/sj-tech-sweden/stagewire/commit/effcd61900f41bf5f5fa9a2190a9bb9b5b7f4694))
* **graph:** DMX universes as nodes with chain authoring, mirrored to the legacy universes and steps (M5 backend) ([54016b4](https://github.com/sj-tech-sweden/stagewire/commit/54016b4e1c499961ccf7f543135f3fd9fe2026d1))
* **graph:** fixtures authored and edited through the graph, mirrored to the legacy fixture rows (M5 backend) ([273d2d3](https://github.com/sj-tech-sweden/stagewire/commit/273d2d3b700bad2eeabba208ed3c86985a5af40b))
* **graph:** idempotent backfill of legacy audio, DMX and power data ([1a38083](https://github.com/sj-tech-sweden/stagewire/commit/1a380838ddd499affe6db99e3d59102efc87b260))
* **graph:** legacy writes mirror into the graph immediately, with graph events ([09b0cea](https://github.com/sj-tech-sweden/stagewire/commit/09b0cea962e4f06b95f33d5aae5e716b4e391c12))
* **graph:** link plot elements to graph nodes and derive cables from the graph ([ab0b9c4](https://github.com/sj-tech-sweden/stagewire/commit/ab0b9c40412d98a098602e629c825388eef3709d))
* **graph:** rigging points, power tree and load assignment through the graph with a rigging & power editor (M7) ([9d6db97](https://github.com/sj-tech-sweden/stagewire/commit/9d6db972119046e257b3afae2d33324a43ffd321))
* **graph:** stage plot elements as graph nodes with link edges, mirrored both ways ([03ce6d6](https://github.com/sj-tech-sweden/stagewire/commit/03ce6d6f3f5f74321b9818ea8b6b70761b11f987))
* **graph:** switch console exports, report contexts and stage-plot cables to the graph ([7e83617](https://github.com/sj-tech-sweden/stagewire/commit/7e83617dc68ad05060cbb788fe851d68baab8627))
* **graph:** sync legacy rows into the graph, leaving graph-edited rows alone ([d97b996](https://github.com/sj-tech-sweden/stagewire/commit/d97b9961d7af50615559552c1843c46f98e63c61))
* **graph:** video lists, inputs, outputs and patch chains authored through the graph with a workspace video editor (M6) ([bf8ae1e](https://github.com/sj-tech-sweden/stagewire/commit/bf8ae1e88c44a17c1d14076ac05de0ca527c79e3))
* **graph:** write graph edits through to the legacy channel list, output, device and patch point rows ([f17c11a](https://github.com/sj-tech-sweden/stagewire/commit/f17c11a41a0f85fab8763a0cd1332be9cf9e316b))
* overload on gear, phase imbalance over fed phases, outlets added from the map, searchable paged jobs list ([b6f83bd](https://github.com/sj-tech-sweden/stagewire/commit/b6f83bdb7e8b9ee601108dce3e9f8d8231e7db94))
* plot elements are graph-native and stage_plot_elements is dropped (migration v2w3x4y5z6a7) ([7c47f9d](https://github.com/sj-tech-sweden/stagewire/commit/7c47f9d5b95556368b03223290335547e512fd46))
* **plot:** stage plot page reads and writes its elements through the graph (M8) ([e4cd2a7](https://github.com/sj-tech-sweden/stagewire/commit/e4cd2a749d5e1417c038854dc52f0e828a0e09d3))
* power nodes and feeds are graph-native; power_nodes and power_node_feeds are dropped (migrations s9t0u1v2w3x4, t0u1v2w3x4y5) ([49dba81](https://github.com/sj-tech-sweden/stagewire/commit/49dba81b315e9471d2b593a05374f9879d8becaf))
* **power:** device power inlet and plugging, extension cords, editable power nodes, long-feed suggestions; drawer edits devices and generic ports take many cables ([08c8ce4](https://github.com/sj-tech-sweden/stagewire/commit/08c8ce40bb347a5a64eb2e7914d92d7399e3cfdf))
* **power:** power sheet report with inlets, cables and extension cords; power inlet in device lists; power connectors join the shared connector catalog ([83e0445](https://github.com/sj-tech-sweden/stagewire/commit/83e044574eac3dfbf6dc0bd29a3d37534322f560))
* **power:** venue power groups, outlets as sources in the power tree and plugging gear into outlets from the map; progress notes ([409cf0b](https://github.com/sj-tech-sweden/stagewire/commit/409cf0b988ba520d287d852436c8b8d80113fb3f))
* **reports:** graph-backed channel list and patch sheet contexts with parity tests ([8a47320](https://github.com/sj-tech-sweden/stagewire/commit/8a473201be23d3f7a2fe5fc1aca7ac75ade696d4))
* rigging points are graph-native and the rigging_points table is dropped (migrations q7r8s9t0u1v2, r8s9t0u1v2w3) ([abccf27](https://github.com/sj-tech-sweden/stagewire/commit/abccf27f09be9eb2d3a233bc3419b4e9e54cb428))
* **rigging:** rigging status on each load and translated power and rigging status labels ([13b6ca0](https://github.com/sj-tech-sweden/stagewire/commit/13b6ca0d87df9a0188a1a5fcb19d4f19c419301e))
* **stockwire:** connector specs contract, device specs endpoint, import connectors and power inlet from products ([4428a29](https://github.com/sj-tech-sweden/stagewire/commit/4428a29706cfffdf2744ac7567db38b147f2d062))
* the workspace is the job page; remove the old job, devices, patch sheets and stage plot pages ([51d12b5](https://github.com/sj-tech-sweden/stagewire/commit/51d12b51f2cc8c54bb171add5f2f9356a1346736))
* **web:** add light/auto/dark theme switching ([6e0ec65](https://github.com/sj-tech-sweden/stagewire/commit/6e0ec65244f94dc0a0e7319b3a4640725c31f592))
* **web:** add light/auto/dark theme switching ([bfa8f56](https://github.com/sj-tech-sweden/stagewire/commit/bfa8f5628330132220b0a7be16994e6edf331488))
* **web:** stage plot cables from the graph, with parity tests; document the cutover roadmap ([71463df](https://github.com/sj-tech-sweden/stagewire/commit/71463dfddf9370b7d5016ea4f7d97b21019589a8))
* **web:** unified job workspace with canvas/list modes, patch drawer and Stockwire catalog ([8774b31](https://github.com/sj-tech-sweden/stagewire/commit/8774b31ee3e0d3c85c9a9c725d832c640b1fc859))
* **workspace:** a channel's source is a linked device that opens in the inspector; edit buttons in the signal flow and the chain dialog ([82cb3e8](https://github.com/sj-tech-sweden/stagewire/commit/82cb3e8c84d08957e83aa2532c91da86b0f1c777))
* **workspace:** bulk-added channels can be patched into a device straight away ([3591a8a](https://github.com/sj-tech-sweden/stagewire/commit/3591a8ab209f10abe8049c2d3e6a7a0b43fad44f))
* **workspace:** camera sensor presets and width calculator in the device dialog ([c16e78d](https://github.com/sj-tech-sweden/stagewire/commit/c16e78d966f02ce4b081cc0eb29380def6766091))
* **workspace:** DMX universes, chains, flow diagram and fixture import in the lights editor (M5) ([e9f5cdf](https://github.com/sj-tech-sweden/stagewire/commit/e9f5cdf87e5d3c340274ced5e37ae9e3a39313f2))
* **workspace:** drag-to-connect, catalog drag-and-drop, case picker and rated phase limit ([4bbb2e1](https://github.com/sj-tech-sweden/stagewire/commit/4bbb2e1e3d5e3c7250f47b1030804d9afc56eab2))
* **workspace:** draw plot elements on the canvas, move and link them through the graph ([befd3f5](https://github.com/sj-tech-sweden/stagewire/commit/befd3f57a82998b473ca67f3757e493fbb7bfbc7))
* **workspace:** draw, clear and save the audience area from the map ([6c292be](https://github.com/sj-tech-sweden/stagewire/commit/6c292befa2f225585ae9b2bcb84c8ccc6418af6b))
* **workspace:** edit the gear behind a channel, output or video chain, and the list's mixer or switcher, from the list ([2dd0ba8](https://github.com/sj-tech-sweden/stagewire/commit/2dd0ba858014bfc892cae70eecee8a0ee7a72035))
* **workspace:** fixture type and mode library with Stockwire import in the lights editor ([1484c7d](https://github.com/sj-tech-sweden/stagewire/commit/1484c7d7eef85e7c62ca11ef66e802aabdad2b7a))
* **workspace:** gear elements (speakers with coverage, cameras, projectors, lights, mixers) on the map with speaker output links and camera video/lens links ([bca3ad1](https://github.com/sj-tech-sweden/stagewire/commit/bca3ad114e58ab187238d5e9d9898c4cb1a2ffbf))
* **workspace:** graph-native channel list editor with chain dialog (M3) ([b297184](https://github.com/sj-tech-sweden/stagewire/commit/b2971842e07300bd2c9abdeab319adb7d26911f8))
* **workspace:** graph-native device editor with ports, specs and effective values (M4) ([199b270](https://github.com/sj-tech-sweden/stagewire/commit/199b270aa31fb970f0b4fccf9f40e96534ac5d13))
* **workspace:** graph-native lights editor with DMX patch grid and overlap checks (M5) ([8ad74ce](https://github.com/sj-tech-sweden/stagewire/commit/8ad74cea887ffec110d300d12c05e384f1ab33b0))
* **workspace:** independent coverage, camera and projector layers, editable stage and venue, plot objects with links, smaller sizable gear and vertical scroll ([209e260](https://github.com/sj-tech-sweden/stagewire/commit/209e260634129dc6fa5e55872b7b9f34de0bb54b))
* **workspace:** job details and Stockwire link, cable routing on the map, bus channels, power connection removal, Stockwire search in patch points and video sources, power report lengths, sticky inspector ([fe25e67](https://github.com/sj-tech-sweden/stagewire/commit/fe25e678c17ccac4730a957ed5baebcbb51fb895))
* **workspace:** own-equipment pickers for stands and channel sources, outlets moved and placed in the new UI ([529ba45](https://github.com/sj-tech-sweden/stagewire/commit/529ba4579d3dcc9ce7e9c414bebfb2f8584fdb94))
* **workspace:** page-scrolling map with hand tool and Space pan, tab order, sticky headers, bulk channels and outputs, stand products and Stockwire sync, power inlet none, patch sheet fix ([5064aa4](https://github.com/sj-tech-sweden/stagewire/commit/5064aa47acb423694d987a44106605cd9bb472d2))
* **workspace:** phone cards for lights and video rows with every editor; power loads stack on phones ([c49b220](https://github.com/sj-tech-sweden/stagewire/commit/c49b220bbe03fe827b5905ca963ac45cfc22fc5f))
* **workspace:** phone cards for sound channels carry every field, with a summary line and a details section ([42c77e3](https://github.com/sj-tech-sweden/stagewire/commit/42c77e3d370f3e56d42358dbb463a0b2487e202d))
* **workspace:** replacing or clearing a channel source removes the device it linked when nothing else uses it; chain chips leave the list rows ([daa2ea7](https://github.com/sj-tech-sweden/stagewire/commit/daa2ea725e9d3aaa0c3a78415e0da986caa6dd2d))
* **workspace:** reroute, hide and reset each cable by hand from the cable list and the map ([a1d92dc](https://github.com/sj-tech-sweden/stagewire/commit/a1d92dca2b4e79e056910af1d158e876e469f7e5))
* **workspace:** set a mixer per channel list and fill the list up to the mixer's inputs and outputs ([29a6ad6](https://github.com/sj-tech-sweden/stagewire/commit/29a6ad6b15be6e64bb61d811388019c3dee8b0ee))
* **workspace:** shared connector kinds with custom additions, wider chain device field, bulk fixture add, header with import/export/PDF reports and tabs ([b257267](https://github.com/sj-tech-sweden/stagewire/commit/b257267dea3ea6a3a0e5828847907322345d7aba))
* **workspace:** signal flow diagrams for chains in the channel list and video editors; progress notes ([cf377d9](https://github.com/sj-tech-sweden/stagewire/commit/cf377d9069022191301cab926e3fc296fa78d940))
* **workspace:** stereo pairing and wireless pack/frequency on channels; edits to different attribute keys no longer conflict ([b7a7155](https://github.com/sj-tech-sweden/stagewire/commit/b7a71553088075501330d2f42094a249b04dbbed))
* **workspace:** the device dialog says which weight and power value is in use ([6e0d5d3](https://github.com/sj-tech-sweden/stagewire/commit/6e0d5d32e75bd684e51ef8bbdb94301c96b97d4f))
* **workspace:** the inspector shows how much of each port is in use ([17cf9ad](https://github.com/sj-tech-sweden/stagewire/commit/17cf9adbe402ea2df4dc78260328a20cb9179488))
* **workspace:** venue and stage frame on the canvas, only placed gear on the plot, connector presets with in/out/both; AGENTS.md asks for explanatory comments ([8773891](https://github.com/sj-tech-sweden/stagewire/commit/8773891fe1168aa70a2dde73fc36f36a8c59d3a0))


### Bug Fixes

* address second branch review findings (universe numbering, partial attribute writes, mirror honesty, step splice) ([fd7e73d](https://github.com/sj-tech-sweden/stagewire/commit/fd7e73d30f2773f67828efc7a951cbe8b37e3d1c))
* address third branch review findings (power edge write-through, chain device guard, load ids, 409 messages) ([d5963b5](https://github.com/sj-tech-sweden/stagewire/commit/d5963b5da87e490b250c37c094d8f8ecabe1c8a4))
* **graph:** address branch review findings (edit protection, twins, attribute merge, sync locking, stockwire fetches) ([598124b](https://github.com/sj-tech-sweden/stagewire/commit/598124bc3863e133bcfcb55aaed0a7ecdd52777d))
* **graph:** channel exports keep an empty label empty; add the legacy/graph parity script used before M9 ([dfc9f77](https://github.com/sj-tech-sweden/stagewire/commit/dfc9f7747657471df2dd347dc48b9e7b3975a753))
* one-phase groups load one phase, tree-based phase chips, hang plain devices, outlet inspector, cables layer toggle, and user-facing messages for silent failures ([ef4e282](https://github.com/sj-tech-sweden/stagewire/commit/ef4e2820513f15e7889b350984dc5998f0ed026a))
* phase imbalance is measured across all three phases again ([dd49ac1](https://github.com/sj-tech-sweden/stagewire/commit/dd49ac1bf0f6ce642348b7820841f4ef2acdbf9f))
* **reports:** a built-in stage plot template without a layout gets the default one ([1ceb668](https://github.com/sj-tech-sweden/stagewire/commit/1ceb6682a799e851ebda32d1b5e65e55684ac381))
* review findings (edge-only prune, clear a device's gone feeder, refuse to drop tables that still hold rows) ([13f31c0](https://github.com/sj-tech-sweden/stagewire/commit/13f31c05fa0d9fb2e45076b1fcb5b1dda2a76896))
* **stockwire:** catalog search and case children against the real dev API ([a4336a0](https://github.com/sj-tech-sweden/stagewire/commit/a4336a000a72a51e60c08baf9eaeda6db077ad76))
* **video:** the graph video reader does not sync on its own (it raced with graph writes) ([aa63c9b](https://github.com/sj-tech-sweden/stagewire/commit/aa63c9b0d62e7068942ee2f7b01328e1caaf7073))
* **web:** a long video chain label no longer pushes the flow button under the next column ([b0eb5ff](https://github.com/sj-tech-sweden/stagewire/commit/b0eb5ffb34f0f35a5954f6b37b725161761b611a))
* **workspace:** port usage is also in the device dialog; Stockwire categories as device kind no longer raise missing translations ([8ecbddd](https://github.com/sj-tech-sweden/stagewire/commit/8ecbddd59d29862a4a32145b27ffe2acd340f432))

## [0.7.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v0.6.0...stagewire-v0.7.0) (2026-10-29)


### Features

* **audience:** audience areas on venues and jobs ([0be71e6](https://github.com/sj-tech-sweden/stagewire/commit/0be71e687db73319f7299bab4a06fbaac28a9cd2))
* **audience:** draw the audience area and route cables around it ([3e573ba](https://github.com/sj-tech-sweden/stagewire/commit/3e573baf70cb1eb96871737c61dbec4cdb154acb))
* **audio:** complete phase one input and stage plot workflows ([77e0410](https://github.com/sj-tech-sweden/stagewire/commit/77e041038a62949b796597e6a2bb7150cef76dc4))
* **cables,stage-plot:** cableway preference setting and a phone-first stage plot ([c77e029](https://github.com/sj-tech-sweden/stagewire/commit/c77e029d0da73ee011edc0ffa1d047e59353979a))
* **cables:** cable from the last output device to each linked speaker or monitor ([cc4fb01](https://github.com/sj-tech-sweden/stagewire/commit/cc4fb012d1d4a2e023c73cb7087fe1046dc07c15))
* **cables:** clearer cable actions and editable cableways ([05080fa](https://github.com/sj-tech-sweden/stagewire/commit/05080fa69c80ee69ae5d04af142b8b35e1dcefba))
* **cables:** group the cable list by cable type ([d557870](https://github.com/sj-tech-sweden/stagewire/commit/d55787020c966fea377153907c7594b52fc6352e))
* **camera:** camera and lens values, with Stockwire or device values ([3bc4cb0](https://github.com/sj-tech-sweden/stagewire/commit/3bc4cb08a91d91b10e236652da92a21e60188cd4))
* **camera:** camera coverage on the stage plot ([0701fbd](https://github.com/sj-tech-sweden/stagewire/commit/0701fbd59e3fb3f6a153f7d9f9221582d69e15e2))
* **camera:** migration for camera and lens values ([08ae606](https://github.com/sj-tech-sweden/stagewire/commit/08ae6067b688e3680f5994ca6acfd3a51df1ed33))
* **camera:** name the new camera device when creating it from the plot ([cb8d345](https://github.com/sj-tech-sweden/stagewire/commit/cb8d345b1b4a532ce351e02d4a8d05564f988d2a))
* **camera:** Panasonic 1/4.7 3MOS sensor preset (estimate) ([98879b6](https://github.com/sj-tech-sweden/stagewire/commit/98879b69e7a90dca61756cc1c0d9e87c51d59b09))
* **camera:** remember coverage toggles and the range or chosen view in the browser ([361317d](https://github.com/sj-tech-sweden/stagewire/commit/361317de5147c499efe4df8dde3da832958eb6fc))
* cameras, projectors, video splits and report coverage ([d88abf8](https://github.com/sj-tech-sweden/stagewire/commit/d88abf87fe277344788f67b314cda53958c25cfc))
* **camera:** sensor calculator and presets; create a camera device from the plot ([0c34932](https://github.com/sj-tech-sweden/stagewire/commit/0c34932e79822efcde0441a72e3784fe3f31028b))
* **camera:** show a zoom's widest and narrowest coverage ([83b2d68](https://github.com/sj-tech-sweden/stagewire/commit/83b2d687012ef3b250683f7517687aca5f450dd6))
* **camera:** switch the camera view between range and chosen focal length ([9b99c91](https://github.com/sj-tech-sweden/stagewire/commit/9b99c91e07c7b9626554d1daa892fb5949caf278))
* **devices,speakers:** mixer I/O from the patch list and speaker specs from Stockwire ([fba3a05](https://github.com/sj-tech-sweden/stagewire/commit/fba3a05b0a951e9011f713475db34122bc4533d9))
* **devices:** camera and lens fields in the device editor ([7eee5ca](https://github.com/sj-tech-sweden/stagewire/commit/7eee5ca25a7f789c10f277e1bc3fd35efda476ab))
* **devices:** devices belong to a sound channel list or a video list ([d5a5bd4](https://github.com/sj-tech-sweden/stagewire/commit/d5a5bd4f1d149c3015d5f3d428f707e502b8d394))
* **devices:** show count sources and Stockwire connectors ([74f1cc6](https://github.com/sj-tech-sweden/stagewire/commit/74f1cc68f5ed21fc0b7af35f492ad62ceb861312))
* **devices:** switcher, router and multiviewer I/O from patch list and Stockwire ([fd781df](https://github.com/sj-tech-sweden/stagewire/commit/fd781df5c958bce97156b9ca54fc7f86c0a3f7ae))
* **dmx:** DMX tree nodes carry the device they stand for ([955166a](https://github.com/sj-tech-sweden/stagewire/commit/955166a6cda989a78caa512bf38c1735b35b8beb))
* **job:** sound and video side by side on the job page ([da44402](https://github.com/sj-tech-sweden/stagewire/commit/da444028fa89c5c0f8a21e5754a07bcdcd99502a))
* **lighting:** a new fixture takes the first free DMX address of its universe ([3066758](https://github.com/sj-tech-sweden/stagewire/commit/3066758709f197d3327cd1fdb708135529a36d53))
* **lighting:** add a fixture type from a Stockwire product in the fixture form ([815d60a](https://github.com/sj-tech-sweden/stagewire/commit/815d60ab4a26c2c31a4f442d8c99b7c151ebfdf9))
* **lighting:** choose or create a fixture type and mode in the fixture form ([1c70c5d](https://github.com/sj-tech-sweden/stagewire/commit/1c70c5d38049c0dd211c62fcca43548a39596ee0))
* **lighting:** DMX address grid in its own popup, first-free suggestion ([69fbed5](https://github.com/sj-tech-sweden/stagewire/commit/69fbed54b779a359ce03635c803f2d3ef4ad6ff3))
* **lighting:** DMX chain editor on the Lights tab ([e20ba9d](https://github.com/sj-tech-sweden/stagewire/commit/e20ba9d42b7e1f5eed5100bafc091705d7bd1a85))
* **lighting:** DMX flow diagram, hide added fixtures, inline device create, plot outlets ([d95384a](https://github.com/sj-tech-sweden/stagewire/commit/d95384a95baf23baf758a384236c0f13ace04fcc))
* **lighting:** fixture patch with CSV and MVR import; weight and power from Stockwire ([c3eec37](https://github.com/sj-tech-sweden/stagewire/commit/c3eec372f6e274ae12a342be27450ee7e730f652))
* **lighting:** fixture types from Stockwire products; DMX and power chains (API) ([cad296d](https://github.com/sj-tech-sweden/stagewire/commit/cad296d40b7fc376b455e9dd7896e49b5b19d13e))
* **lighting:** fixture types with several modes; single- and three-phase circuits ([458097a](https://github.com/sj-tech-sweden/stagewire/commit/458097ae4b55123d6bf4296c152dfdc77eaff793))
* **lighting:** fixtures on the stage plot and a fixture patch PDF (EN/SV) ([118c13f](https://github.com/sj-tech-sweden/stagewire/commit/118c13f43d538049683e05c7853fdc8b8f293c5c))
* **lighting:** lights is a tab on the job page, next to sound and video ([7841fc1](https://github.com/sj-tech-sweden/stagewire/commit/7841fc1cdf61bbc486ceacbe36fb827a17d9a8d3))
* **lights:** overlap check on the DMX address before saving ([0fd00ab](https://github.com/sj-tech-sweden/stagewire/commit/0fd00abf70432479cb8fc134d4583349c6445d23))
* **patch-sheets:** video sheets per device ([f1d34ba](https://github.com/sj-tech-sweden/stagewire/commit/f1d34baab0fcc1b63436d642855f585dd4c01169))
* **plot:** fixtures sit under a Lighting category; draw power cables on the plot ([6f9e719](https://github.com/sj-tech-sweden/stagewire/commit/6f9e7194c50995333d7ca9b73e14cbda7c3179f4))
* **power:** connector catalog and the power tree calculation ([b33f767](https://github.com/sj-tech-sweden/stagewire/commit/b33f767a3abcb6181db08a593d972185bee49527))
* **power:** edit a node in the power tree; fördelning vs breakout hint ([995c858](https://github.com/sj-tech-sweden/stagewire/commit/995c85846f9ea3e17b3190641a0c4470872492d5))
* **power:** installation wiring connectors; a power node can stand for a device ([7587475](https://github.com/sj-tech-sweden/stagewire/commit/7587475510be029742a597d10f871f7d28b5ecec))
* **power:** outlets as palette item, merge power feeds, and power-node graph on plot ([5163613](https://github.com/sj-tech-sweden/stagewire/commit/5163613c89e42ce89450c253141cc68d789c8a9e))
* **power:** Rigging & power tab shows the power tree; lights picks a node and connector ([41db1a6](https://github.com/sj-tech-sweden/stagewire/commit/41db1a6085cf3f12bf7caba2f23fe2a74e63321e))
* **power:** the power tree replaces distros and circuits; venue power outlets ([25c0ebc](https://github.com/sj-tech-sweden/stagewire/commit/25c0ebc6c1e7aa8200ea80abe2a1d99ada9c8f81))
* **projector:** image aspect ratio on projector devices ([5533762](https://github.com/sj-tech-sweden/stagewire/commit/5533762981bb766700e4d9d1b3183d9570b97ef5))
* **projector:** projector and screen on the stage plot with the throw cone and fit ([079d525](https://github.com/sj-tech-sweden/stagewire/commit/079d525a336bd6d23a878e6115a8056f237abc5a))
* **projector:** throw ratio drives the image, wall projection, thin screens, report layout preview ([704ed49](https://github.com/sj-tech-sweden/stagewire/commit/704ed4933e84020561bd07cc7678f4a34c29f332))
* **projector:** throw ratio range on projector devices ([b2e4e0e](https://github.com/sj-tech-sweden/stagewire/commit/b2e4e0e202274f89ad13e792f33ec21e21df06e4))
* **reports:** add generic bilingual report editor ([597c0a1](https://github.com/sj-tech-sweden/stagewire/commit/597c0a1e99f75d8e1d65b8f4da2fa27ac1669848))
* **rigging:** Rigging & power tab on the job page, and docs ([e36bc18](https://github.com/sj-tech-sweden/stagewire/commit/e36bc186fd3b7d7ee3589078640f075175a7f5b8))
* **rigging:** trusses, distros and circuits; weight and power loads for sound, video and lighting ([6105697](https://github.com/sj-tech-sweden/stagewire/commit/6105697b1b675bec9e4087c1a5a397b7a7edc406))
* **speakers:** rotate buttons, add-speaker dialog, output-only links and upright labels ([edf9514](https://github.com/sj-tech-sweden/stagewire/commit/edf95147a4fd412425cbd763410387b8584c58bd))
* **stage-plot:** audience area in the palette; network and patchbays under Other ([ad90b9a](https://github.com/sj-tech-sweden/stagewire/commit/ad90b9a3bb2a8cb49b4e234fe146aca41f1d8ba9))
* **stage-plot:** mixer and switcher objects on the plot ([1390d75](https://github.com/sj-tech-sweden/stagewire/commit/1390d7544c08fe834b026639e9285ec6bc454f80))
* **stage-plot:** show or hide sound, video, stage and other ([eedd5fc](https://github.com/sj-tech-sweden/stagewire/commit/eedd5fcf0488535956b1606782e3888c878798a3))
* **stage-plot:** speakers start facing down the plot ([2a93aec](https://github.com/sj-tech-sweden/stagewire/commit/2a93aecd1b8075029d81cae5c2fda483a79e7e4b))
* **stage:** DMX cables and venue power outlets on the stage plot ([1b504f7](https://github.com/sj-tech-sweden/stagewire/commit/1b504f7a2181360b1023e8bbe9b01dccd89b8ede))
* **staging:** lighting, rigging & power, video, camera, projector and speakers ([a1d6baf](https://github.com/sj-tech-sweden/stagewire/commit/a1d6bafce02c0db82578413dedc53b02ea28ca8b))
* venues library, venue-sized stage plot and speaker coverage ([3593a23](https://github.com/sj-tech-sweden/stagewire/commit/3593a23ac9d1e1d934627e730c3082901068ed4a))
* **venues,speakers:** venue library UI, venue-sized stage plot and speaker coverage ([59fc2c7](https://github.com/sj-tech-sweden/stagewire/commit/59fc2c714674c83066720196bb4654c81871a56e))
* **video,sound:** flow inside the edit dialog, list-named links and per-list mixers ([54704f3](https://github.com/sj-tech-sweden/stagewire/commit/54704f3482d6a6cb9f98209037b3565c6da73203))
* **video:** bulk add inputs and outputs, switcher from Stockwire, phone dropdown ([fdc102d](https://github.com/sj-tech-sweden/stagewire/commit/fdc102df31898be2449a544b6044c0529cd64f2a))
* **video:** bulk add inputs and outputs, video outputs, switcher on the list ([8b29aa2](https://github.com/sj-tech-sweden/stagewire/commit/8b29aa20aebff29a9b519648b82390cd9f2b63f6))
* **video:** camera input lists, inputs and switcher patch points ([0d58219](https://github.com/sj-tech-sweden/stagewire/commit/0d5821956784d8a8e8ab061a8e743d5cbad56268))
* **video:** create devices from the patch list, signal flow and view-aware back ([990ab46](https://github.com/sj-tech-sweden/stagewire/commit/990ab46aa5ba36a4c4554f7703174d5f23738659))
* **video:** edit inputs and outputs, and fill the list from its switcher ([ddebeae](https://github.com/sj-tech-sweden/stagewire/commit/ddebeae81bb520c4db498bc738f28559dc365ac5))
* **video:** full patch flow editor for inputs and outputs ([d428798](https://github.com/sj-tech-sweden/stagewire/commit/d4287982346d757249af2a8ff40c219164e55f22))
* **video:** projectors are output-chain devices only; signal flow shows ports ([79ffcf6](https://github.com/sj-tech-sweden/stagewire/commit/79ffcf614bd0687db9980568ad6f7ffe8e5b33f4))
* **video:** projectors take their signal from an output chain, not a video input ([28af44b](https://github.com/sj-tech-sweden/stagewire/commit/28af44be04ddde3682704a280ec2fed90603bfa8))
* **video:** source and input ports on video chain steps ([58a9152](https://github.com/sj-tech-sweden/stagewire/commit/58a91522875ee9d8789641e3e672df1b56d23bb6))
* **video:** video inputs page, camera stage elements and camera cables ([80c253a](https://github.com/sj-tech-sweden/stagewire/commit/80c253a3a96523fc211a4353395a83eedbf228ad))
* **video:** video outputs can split, and a step can take from any earlier step ([e44a755](https://github.com/sj-tech-sweden/stagewire/commit/e44a755bc7c15fc5ba17e0b55decc558485fd033))


### Bug Fixes

* **cables:** keep action icons; use a glyph the icon font renders ([822fea5](https://github.com/sj-tech-sweden/stagewire/commit/822fea5e6688a48d84b7a749bc7902e7a9cd7cbf))
* **cables:** lay out cable actions on their own line ([a0004b0](https://github.com/sj-tech-sweden/stagewire/commit/a0004b0f4f3a07bcb6584599f93b5ed7a234f8be))
* **cables:** route to the cheapest of direct, or via any cableway ([98ab064](https://github.com/sj-tech-sweden/stagewire/commit/98ab064eb1c17b832e9d0f1e22c33ff4d06f15ad))
* **camera:** accept decimal fractions in sensor diagonals ([cf6fa56](https://github.com/sj-tech-sweden/stagewire/commit/cf6fa56f81e8a182bacb0301ddfb36c2c7976738))
* **camera:** draw camera coverage above the stage ([b13c05d](https://github.com/sj-tech-sweden/stagewire/commit/b13c05dec3d8584797757e5a665dfbdbdb8842c8))
* **camera:** draw sound coverage above the stage too ([45c69db](https://github.com/sj-tech-sweden/stagewire/commit/45c69db81f5fb92326102287e25a2334502ff74c))
* **camera:** keep inch precision when the sensor diagonal unit changes ([2ba9bfb](https://github.com/sj-tech-sweden/stagewire/commit/2ba9bfbf5ed92daac657d411f29f287bef8e778e))
* **e2e:** mock video-lists and camera-specs in reports patchpoint test ([d39d59f](https://github.com/sj-tech-sweden/stagewire/commit/d39d59ffad35f523070ddaead5b26810b2ce6b0d))
* **e2e:** unblock channel workflow on migrated databases ([08785b4](https://github.com/sj-tech-sweden/stagewire/commit/08785b453463358862e4515e507c04819fa36ff4))
* **lighting:** map fixture step to fixture id, rate install outlets, drop dead connector branch ([c9c5fab](https://github.com/sj-tech-sweden/stagewire/commit/c9c5fabc368524951a3ddf8882657d3a300190de))
* make PR [#52](https://github.com/sj-tech-sweden/stagewire/issues/52) pass CI (rigging PATCH 500, outlet wiring, CORS) ([60a932d](https://github.com/sj-tech-sweden/stagewire/commit/60a932d36d45cd6bd1b3d2ef6669414eba31c172))
* **projector:** the target screen must sit inside the projector's throw angle ([68eb09f](https://github.com/sj-tech-sweden/stagewire/commit/68eb09fbf6029916c7f9a95c9e5e59aa48029c53))
* **reports:** stage plot report uses the plot's cable routing and coverage ([d7c1a0d](https://github.com/sj-tech-sweden/stagewire/commit/d7c1a0d29dfb97e1c4e32e28c4fdbd67e872edf0))
* **signal-flow:** define modeLabel, load devices on the job page, name unplaced cable ends ([7bb5aa1](https://github.com/sj-tech-sweden/stagewire/commit/7bb5aa13e36ffdbc6c0ef8a38ff50bc6d1893000))
* **stage-plot:** a slow stage save no longer undoes a cable change ([7961164](https://github.com/sj-tech-sweden/stagewire/commit/79611640ff3dac305691faced91c5890a73fae81))
* **stage-plot:** cable ends at the drawn centre, joined cableways and working rotate handle ([868f368](https://github.com/sj-tech-sweden/stagewire/commit/868f36809f861ab7a0a17cdc2b60418a5df93f97))
* **stage-plot:** show the linked video input right under the linked channel ([952abf5](https://github.com/sj-tech-sweden/stagewire/commit/952abf5a9e59f1046c7f8466d31859a0fa5a96e9))
* **stockwire:** read weight and power from the product's top-level fields ([e539b23](https://github.com/sj-tech-sweden/stagewire/commit/e539b23cf31017a8100ca73dce6351aaaa1a615d))
* **video:** a device created from a patch step is chosen at once; Enter saves it ([8157b43](https://github.com/sj-tech-sweden/stagewire/commit/8157b43623f862d716c9de293fb87be6890110dc))
* **video:** signal flow is a tree; a typed device name chooses that device ([074e182](https://github.com/sj-tech-sweden/stagewire/commit/074e1828e298db83b3f76512df9d7ce6d33f0b86))

## [0.6.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v0.5.0...stagewire-v0.6.0) (2026-10-24)


### Features

* **audio:** add Device entity linking whole boxes to plot and wire flow ([f8604af](https://github.com/sj-tech-sweden/stagewire/commit/f8604af33a746944d6c082f42b7abc7cfabb157a))
* **audio:** connect device manager to channel editor and add device capacity ([3a68736](https://github.com/sj-tech-sweden/stagewire/commit/3a68736e873458c99adf05a89a44b12d3fd125e6))
* **audio:** granular device port groups with chain-position-derived in/out ([5aac82f](https://github.com/sj-tech-sweden/stagewire/commit/5aac82f108d0593ece79e2e7b22a8134ccde7a71))
* cables on the stage plot with cableways, rerouting and length list ([66b9122](https://github.com/sj-tech-sweden/stagewire/commit/66b912209a22ca6f901e0b5f32ef2ed4e1bcc591))
* channel on-stage column shows linked performers/instruments; open linked channel/device from stage plot ([04da114](https://github.com/sj-tech-sweden/stagewire/commit/04da114cb34bb9847cb3cd1d2cffcb891ae05a8b))
* device-level stockwire products; drop patch point names; outputs linked to devices ([61a0581](https://github.com/sj-tech-sweden/stagewire/commit/61a05810b0e52ff255653aedab35336b5f21b506))
* link devices when building patch points; per-channel stage highlight ([ea3e3a9](https://github.com/sj-tech-sweden/stagewire/commit/ea3e3a9ac3a24e8178f90a20ce18c01406982f99))
* make devices/connectors/patch-sheets fully device-driven ([e81c23f](https://github.com/sj-tech-sweden/stagewire/commit/e81c23f75b3d53f8e2fa0552331b5b5765886093))
* mandatory device linking; full signal flow and on-stage labels ([19c4447](https://github.com/sj-tech-sweden/stagewire/commit/19c44471b8bfe42660409aeda1de434ae71a3890))
* source cables from mic/DI (or performer) and channel-wide cable highlight ([a99a1aa](https://github.com/sj-tech-sweden/stagewire/commit/a99a1aa8adc583d9ced0cf7aa926be17f828d3b7))
* **stage-plot:** render uploaded images in the mini stage plot too ([debce4e](https://github.com/sj-tech-sweden/stagewire/commit/debce4ec6c3d877d8b62e832b0648199d166a68c))
* **stage-plot:** show uploaded images on the map instead of the coloured box ([cf66956](https://github.com/sj-tech-sweden/stagewire/commit/cf66956b8b4c0dde4c5ee681916a350447a5e57c))
* **stage-plot:** stage size, per-element size/image, channel + patch-point links ([dea5280](https://github.com/sj-tech-sweden/stagewire/commit/dea52808f242c110d503dbc485aedd783f61235a))
* upload stage-plot element images (file picker + drag-and-drop) served from /static ([377fb86](https://github.com/sj-tech-sweden/stagewire/commit/377fb86fef03d285296c20d1843de4d447174b90))
* **web:** interactive Konva stage-plot editor ([896b95e](https://github.com/sj-tech-sweden/stagewire/commit/896b95eeaea40cbf11230b1d14f27ebfceb0f6d3))


### Bug Fixes

* quiet SQL logging by default and degrade stockwire catalog gracefully ([9dc6aec](https://github.com/sj-tech-sweden/stagewire/commit/9dc6aecd1d4d9d427bf7bdf23ac67020d309bb96))
* **stage-plot:** resolve vue-konva warning and improve patch-point linking ([7c5e0c6](https://github.com/sj-tech-sweden/stagewire/commit/7c5e0c69cb223ba395c4c3950b63bd6fbab2ccd1))
* **web:** auto-link new channel's default patch point to a Mixer device ([65a29b9](https://github.com/sj-tech-sweden/stagewire/commit/65a29b99d8f40618f7e0a93ab880de40060f305a))
* **web:** move channel-list sidebar behind a dropdown on mobile ([af94b26](https://github.com/sj-tech-sweden/stagewire/commit/af94b26a5830021864284646cec0db526cac8c78))
* **web:** move channel-list sidebar behind a dropdown on mobile ([afe34da](https://github.com/sj-tech-sweden/stagewire/commit/afe34dad0fffb2b4dd3deadbd884600e9ca26fa2))

## [0.5.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v0.4.0...stagewire-v0.5.0) (2026-10-23)


### Features

* **web:** add favicon.io favicon pack and web manifest ([0b7bb70](https://github.com/sj-tech-sweden/stagewire/commit/0b7bb70f41d549bf85ab5dad7052c44484a523f7))
* **web:** add favicon.io favicon pack and web manifest ([dc28196](https://github.com/sj-tech-sweden/stagewire/commit/dc281964899a65fdb629b1df7c7af593ce9f6f6e))
* **web:** make table-heavy pages mobile-friendly with cards ([4bcb744](https://github.com/sj-tech-sweden/stagewire/commit/4bcb744dfb47a94fc5d889baf0d45006cb7cda96))
* **web:** mobile-friendly cards for table-heavy pages ([b950e69](https://github.com/sj-tech-sweden/stagewire/commit/b950e6943bc361d8bc65f05027341a901d53b516))


### Bug Fixes

* **deps:** update frontend dependencies ([8fea682](https://github.com/sj-tech-sweden/stagewire/commit/8fea682a0d2e4c5b54f7b4adc9200e5d925ad9cd))
* **deps:** update frontend dependencies (major) ([ed97ec3](https://github.com/sj-tech-sweden/stagewire/commit/ed97ec31f2647bc5f706b0892477afde7ffbabae))
* **web:** bind quasar dev server with -H instead of unsupported --host ([a2d9e67](https://github.com/sj-tech-sweden/stagewire/commit/a2d9e671802cc30539b2fb7fbde5f2e4fe7879f0))
* **web:** inject env via import.meta.env after app-vite v3 upgrade ([2e1fd5c](https://github.com/sj-tech-sweden/stagewire/commit/2e1fd5cf8d4068471c0a39211ebcec60166bcb6f))
* **web:** migrate ESLint to flat config (eslint.config.js) for ESLint 10 ([2c3d736](https://github.com/sj-tech-sweden/stagewire/commit/2c3d7368cddd9e82a2659d83914fa28ad425eaaa))
* **web:** migrate ESLint to flat config for ESLint 10 ([1c65f4b](https://github.com/sj-tech-sweden/stagewire/commit/1c65f4b3ae719abaf9344249112549adace9ec68))

## [0.4.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v0.3.0...stagewire-v0.4.0) (2026-10-23)


### Features

* add console channel-list export plugins (CSV/XLSX + Allen & Heath QU/CQ/GLD) ([eb882b7](https://github.com/sj-tech-sweden/stagewire/commit/eb882b7c20c6a1c2055f4470503a3a2507a58759))
* console channel-list export plugins (CSV/XLSX + Allen & Heath QU/CQ/GLD) ([f4018ce](https://github.com/sj-tech-sweden/stagewire/commit/f4018ce8d6c60facc2c6f31be5f7967af4e591f2))


### Bug Fixes

* **deps:** update dependency @quasar/extras to v2 ([1921b59](https://github.com/sj-tech-sweden/stagewire/commit/1921b594e52b3bc50dd0dcde16b96584274905d3))
* **deps:** update dependency @quasar/extras to v2 ([bd174a3](https://github.com/sj-tech-sweden/stagewire/commit/bd174a35063b8f896ba501c72bc77208e16889dc))
* **deps:** update dependency konva to v10 ([d194f75](https://github.com/sj-tech-sweden/stagewire/commit/d194f75a49948f4741f84048a831d4cb50ebc170))
* **deps:** update dependency konva to v10 ([974e6c7](https://github.com/sj-tech-sweden/stagewire/commit/974e6c756947809600a5d44242c20a3d667e9101))
* **deps:** update dependency marked to v18 ([eb26d32](https://github.com/sj-tech-sweden/stagewire/commit/eb26d32fcedd4470ccaf2df45a1488e8afaeed96))
* **deps:** update dependency marked to v18 ([63b512c](https://github.com/sj-tech-sweden/stagewire/commit/63b512c97c928f2104ea842f182cc41b573638e4))
* normalize DATABASE_URL to psycopg3 so cnpg migrations succeed ([accff89](https://github.com/sj-tech-sweden/stagewire/commit/accff892af22afb1beb1e44df9db95d6d94db3da))
* normalize DATABASE_URL to psycopg3 so cnpg migrations succeed ([510709c](https://github.com/sj-tech-sweden/stagewire/commit/510709ca2522d26c815aede78b9bcde44c653b2b))

## [0.3.0](https://github.com/sj-tech-sweden/stagewire/compare/stagewire-v0.2.0...stagewire-v0.3.0) (2026-10-22)


### Features

* implement Stagewire stage-plot, patch lists, and stockwire-rental integration ([62b3efd](https://github.com/sj-tech-sweden/stagewire/commit/62b3efd95bc446b3c40d200abb186d0ebb27642d))


### Bug Fixes

* **e2e:** make login helper wait for authenticated UI, not URL ([7c07679](https://github.com/sj-tech-sweden/stagewire/commit/7c0767934fb815e0200a0920a8ed7e1e39b2adae))
* **web:** align channels e2e spec with dialog-based UI ([092957c](https://github.com/sj-tech-sweden/stagewire/commit/092957cf4808523ddd50cd32c3dab1459a3db6af))
* **web:** resolve API base URL at runtime from Pod env ([e6ee388](https://github.com/sj-tech-sweden/stagewire/commit/e6ee388a094ad54f75512d44d1fe59768c2455a4))
* **web:** silence v-html XSS lint warning on MarkdownText ([deb8c43](https://github.com/sj-tech-sweden/stagewire/commit/deb8c43464ad113d8251ccfeddc9fe3b73085b4b))
