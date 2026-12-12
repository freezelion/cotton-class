<template>
  <view class="u-page page-ai-chat">
    <!--
      ★ 2026-12-12（用户原话「我说的小喇叭放到顶部是最顶部的绿色区域」）：
      H5 端关掉原生导航栏（pages.json h5.titleNView=false），自绘同色绿条——
      左返回（顶替原来的 ×，× 与它功能重复已删）、中标题、右小喇叭。
      小程序/App 端仍用原生导航栏（胶囊不能挡），喇叭退到 banner 右缘。
    -->
    <!-- #ifdef H5 -->
    <view class="page-ai-chat__navbar">
      <view
        class="page-ai-chat__navbar-back"
        role="button"
        tabindex="0"
        aria-label="返回上一页"
        @click="backTo"
        @keydown="onToolKey(backTo, $event)"
      >‹</view>
      <text class="page-ai-chat__navbar-title">AI 助手</text>
      <view
        class="page-ai-chat__navbar-speaker"
        :class="{ 'page-ai-chat__navbar-speaker--off': !ttsOn }"
        role="button"
        tabindex="0"
        :aria-label="ttsOn ? '🔊 朗读已开，点一下关闭' : '🔇 朗读已关，点一下打开'"
        @click="toggleTts"
        @longpress="openVoicePanel"
        @keydown="onToolKey(toggleTts, $event)"
      >{{ ttsOn ? '🔊' : '🔇' }}</view>
      <!-- 齿轮：选音色（比「长按喇叭」好发现） -->
      <view
        class="page-ai-chat__navbar-gear"
        role="button"
        tabindex="0"
        aria-label="选择朗读音色"
        @click="openVoicePanel"
        @keydown="onToolKey(openVoicePanel, $event)"
      >⚙</view>
    </view>
    <!-- #endif -->

    <!--
      ★ 2026-12-12 用户原话「语音虽然是女生但是有些成熟，有其他选择吗？」：
      **长按喇叭**打开音色选择（列出系统里的中文音色，可试听，选中即记忆）。
      点一下喇叭仍是开/关；不与既有手势冲突。
    -->
    <view v-if="showVoicePanel" class="page-ai-chat__voice-mask" @click="showVoicePanel = false">
      <view class="page-ai-chat__voice-panel" @click.stop>
        <text class="page-ai-chat__voice-title">选一个声音</text>
        <text class="page-ai-chat__voice-hint">点一条试听；选中的下次就用它</text>
        <scroll-view scroll-y class="page-ai-chat__voice-list">
          <view
            v-for="v in voices"
            :key="v.uri"
            class="page-ai-chat__voice-item"
            :class="{ 'page-ai-chat__voice-item--on': v.name === voiceName }"
            role="button"
            tabindex="0"
            @click="pickVoice(v)"
            @keydown="onToolKey(pickVoice, $event, v)"
          >
            <text class="page-ai-chat__voice-name">{{ v.name }}</text>
            <text class="page-ai-chat__voice-lang">{{ v.lang }}</text>
          </view>
          <text v-if="!voices.length" class="page-ai-chat__voice-empty">
            这台设备没有可用的中文语音
          </text>
        </scroll-view>
        <view class="page-ai-chat__voice-close" role="button" tabindex="0" @click="showVoicePanel = false">知道了</view>
      </view>
    </view>

    <!-- ── 头部：棉棉 + AI 助手 + 退出 ─────────────────────── -->
    <view class="u-hero page-ai-chat__hero">
      <!--
        ★ 2026-12-11（用户原话「点击以后反而形象没有了，应该在 AI 界面形象更加明显，
          甚至融合在界面设计里面」）：对话页头部放**大号分层棉棉**（96px），
          背景层漂移 + 形象层呼吸，并且**跟着对话状态换表情**（见 chatMood）。
      -->
      <!--
        ★ 2026-12-11 用户原话（两轮）：
          「整个 Title 界面都是他的空间，它可以偶尔飘来飘去/走来走去移动。不用一直在固定区域，
            也不要一直一个动画。」
          「AI界面的顶部title的背景就应该是背景图，它在那一条左右运动-跑跳走，或者飘来飘去
            （不用上下）」「现在是带着背景移动，很不合理」
        ⇒ **title 条本身铺满背景图（静止不动）**；**角色单独在条上左右活动**：
          跑 / 跳 / 走 / 飘 四种动作轮换 + 随机间隔（3.2–9 秒）。
      -->
      <image class="page-ai-chat__hero-bg" :src="heroBg" mode="aspectFill" aria-hidden="true" />
      <view
        class="page-ai-chat__hero-pet"
        :class="'page-ai-chat__hero-pet--' + roamActionName + ' page-ai-chat__hero-pet--face-' + roamFacing"
        :style="roamStyle"
        role="img"
        :aria-label="'棉棉 ' + petChatLabel"
      >
        <view class="page-ai-chat__hero-shadow" aria-hidden="true"></view>
        <image class="page-ai-chat__hero-char" :src="heroChar" mode="aspectFit" aria-hidden="true" />
      </view>
      <view class="u-hero__text">
        <!-- #ifndef H5 -->
        <text class="u-hero__title">AI 助手</text>
        <!-- #endif -->
        <text v-if="context" class="page-ai-chat__context">{{ context }}</text>
      </view>
      <!--
        ★ 2026-12-12 用户二轮反馈：等待语（「让我看看…」）放在**棉棉头顶卡通对话框**
        （带小尾巴、跟着角色走）；**正常回答内容回对话区**，不再抽到顶部横条。
      -->
      <view
        v-if="thinking"
        class="page-ai-chat__think-bubble"
        :style="thinkBubbleStyle"
        role="status"
        aria-live="polite"
      >
        <view class="page-ai-chat__thinking" :class="'page-ai-chat__thinking--' + thinkingStyle">
          <text class="page-ai-chat__thinking-text">{{ thinkingText }}</text>
        </view>
        <view
          class="page-ai-chat__think-tail"
          :class="'page-ai-chat__think-tail--' + tailSide"
          aria-hidden="true"
        ></view>
      </view>
      <!--
        ★ 2026-12-12（用户原话「小喇叭放到顶部=最顶部的绿色区域」）：
        H5 绿条上已放 navbar-speaker；这里的是**小程序/App 端**的喇叭（banner 右上角）。
      -->
      <!-- #ifndef H5 -->
      <view
        class="page-ai-chat__speaker"
        :class="{ 'page-ai-chat__speaker--off': !ttsOn }"
        role="button"
        tabindex="0"
        :aria-label="ttsOn ? '🔊 朗读已开，点一下关闭' : '🔇 朗读已关，点一下打开'"
        @click="toggleTts"
        @keydown="onToolKey(toggleTts, $event)"
      >{{ ttsOn ? '🔊' : '🔇' }}</view>
      <!-- #endif -->
    </view>

    <!-- ── 对话流：只在内存里，关掉页面就没了（§11 不做历史存储） ── -->
    <scroll-view
      scroll-y
      class="page-ai-chat__stream"
      :scroll-top="scrollTop"
      role="log"
      aria-label="对话记录"
    >
      <!--
        ★ 2026-12-12：对话内容**倒序**显示（最新在上）⇒ 永远看顶部最新，不用往上滚。
          顶部气泡里那条不重复渲染。
      -->
      <view
        v-for="msg in reversedMessages"
        :key="msg.id"
        class="page-ai-chat__row"
        :class="rowClass(msg)"
      >
        <view v-if="msg.role === 'ai'" class="page-ai-chat__avatar" aria-hidden="true">
          <image
            class="page-ai-chat__avatar-img"
            :src="avatarChar"
            mode="aspectFit"
            alt=""
          />
        </view>

        <view class="page-ai-chat__bubble" :class="'page-ai-chat__bubble--' + msg.kind">
          <!-- 我的文字 / 棉棉的一句话 -->
          <text v-if="msg.kind === 'text' || msg.kind === 'ai'" class="page-ai-chat__text">{{ msg.text }}</text>

          <!-- 我的照片缩略图 -->
          <view v-else-if="msg.kind === 'photo'" class="page-ai-chat__photo">
            <image class="page-ai-chat__photo-img" :src="msg.path" mode="aspectFill" alt="我发来的课表照片" />
            <text class="page-ai-chat__photo-label">{{ msg.text }}</text>
          </view>

          <!-- 没听清 / 草案退化：统一口径，不露技术错误 -->
          <view v-else-if="msg.kind === 'degraded'" class="page-ai-chat__degraded" role="status">
            <text class="page-ai-chat__text">{{ msg.text }}</text>
          </view>

          <view v-else-if="msg.kind === 'risk'" class="page-ai-chat__risk" role="status">
            <text class="page-ai-chat__text">{{ msg.text }}</text>
          </view>

          <!-- 草案卡：AI 只复述，绝不写库；只有「就这样」走 confirm -->
          <view v-else-if="msg.kind === 'draft'" class="page-ai-chat__draft">
            <text class="page-ai-chat__text">{{ msg.text }}</text>
            <view class="page-ai-chat__draft-card">
              <view class="page-ai-chat__draft-head">
                <text class="page-ai-chat__draft-pill">草案</text>
                <text class="page-ai-chat__draft-note">确认前不会保存</text>
              </view>
              <text class="page-ai-chat__draft-summary">{{ msg.card.summary }}</text>
              <!--
                ★ 2026-12-11 成员 chip 直选：不用再「重新说一句、带上孩子名字」，
                  在草案卡上点一下就选中/取消上课对象（家长不是上课对象，不出现）。
              -->
              <view v-if="memberChips.length" class="page-ai-chat__draft-members">
                <text class="page-ai-chat__draft-members-label">{{ chipHint(msg.card) }}</text>
                <view class="page-ai-chat__draft-members-row">
                  <view
                    v-for="m in memberChips"
                    :key="m.id"
                    class="page-ai-chat__chip"
                    :class="{ 'page-ai-chat__chip--on': isChipOn(msg.card, m) }"
                    role="checkbox"
                    tabindex="0"
                    :aria-checked="isChipOn(msg.card, m) ? 'true' : 'false'"
                    :aria-label="'选择 ' + m.name + ' 上这门课'"
                    @click="toggleMemberChip(msg.card, m)"
                    @keydown="onDraftKey(toggleMemberChip, msg.card, $event, m)"
                  >{{ m.name }}</view>
                </view>
              </view>
              <view v-if="isRedCard(msg.card)" class="page-ai-chat__draft-risk" role="status">
                这一步不可撤销，请确认
              </view>
              <!-- ★ 2026-12-11：确认失败/缺成员必须有可见原因（不许"点了没反应"） -->
              <view v-if="msg.card.error" class="page-ai-chat__draft-error" role="alert">
                {{ msg.card.error }}
              </view>
              <view class="page-ai-chat__draft-actions">
                <view
                  class="page-ai-chat__draft-btn page-ai-chat__draft-btn--ghost"
                  role="button"
                  tabindex="0"
                  :aria-label="'改一下：' + msg.card.summary"
                  @click="onEdit(msg.card)"
                  @keydown="onDraftKey(onEdit, msg.card, $event)"
                >改一下</view>
                <view
                  v-if="!msg.card.done"
                  class="page-ai-chat__draft-btn page-ai-chat__draft-btn--main"
                  :class="{ 'page-ai-chat__draft-btn--danger': isRedCard(msg.card) }"
                  role="button"
                  tabindex="0"
                  :aria-label="isRedCard(msg.card) ? '就这样，不可撤销，请再确认一次' : '就这样，保存这份草案'"
                  @click="onConfirm(msg.card)"
                  @keydown="onDraftKey(onConfirm, msg.card, $event)"
                >{{ msg.card.busy ? '确认中…' : '就这样' }}</view>
                <text v-else class="page-ai-chat__done">已安排</text>
              </view>
            </view>
          </view>
        </view>
      </view>
    </scroll-view>

    <!-- ── 我的棉棉：可折叠养成区块（116 / P2，底部不新开页面）── -->
    <view class="page-ai-chat__care">
      <view
        class="page-ai-chat__care-head"
        role="button"
        tabindex="0"
        :aria-expanded="careOpen ? 'true' : 'false'"
        :aria-label="'我的棉棉，' + stageLabel + ' · ' + moodLabel + ' · ' + petShells + ' 铃，' + (careOpen ? '收起' : '展开') + '养成面板'"
        @click="toggleCare"
        @keydown="onCareKey"
      >
        <text class="u-strong page-ai-chat__care-title">我的棉棉</text>
        <text class="page-ai-chat__care-summary">{{ stageLabel }} · {{ moodLabel }} · {{ petShells }} 铃</text>
      </view>

      <view v-if="careOpen" class="page-ai-chat__care-body">
        <!-- ★ S4 多只一起养：并排头像切换，点谁就把当前宠物切到谁；单只不渲染 -->
        <view v-if="petChipsList.length > 1" class="page-ai-chat__pets" aria-label="切换棉棉">
          <view
            v-for="p in petChipsList"
            :key="p.pet_id"
            class="page-ai-chat__pet-chip"
            :class="{ 'page-ai-chat__pet-chip--on': p.pet_id === currentPetId }"
            role="button"
            tabindex="0"
            :aria-pressed="p.pet_id === currentPetId ? 'true' : 'false'"
            :aria-label="'切换到 ' + p.name + '，' + p.shells + ' 铃' + (p.weak ? '，有点没力气' : '')"
            @click="switchPet(p.pet_id)"
            @keydown="onToolKey(() => switchPet(p.pet_id), $event)"
          >
            <image
              class="page-ai-chat__pet-chip-img"
              :src="stageImage(p.stage, p.weak ? 'sad' : 'smile')"
              mode="aspectFit"
              alt=""
              aria-hidden="true"
            />
            <text class="page-ai-chat__pet-chip-name">{{ p.name }}</text>
          </view>
        </view>

        <view class="page-ai-chat__care-pet">
          <!-- 可点元素一律 view：长按 400ms 抚摸，键盘 Enter/Space 同样可抚摸 -->
          <view
            class="page-ai-chat__care-tap"
            :class="{ 'page-ai-chat__care-tap--hop': petHopping }"
            role="button"
            tabindex="0"
            :aria-label="'抚摸棉棉，长按 400 毫秒或按回车，当前' + moodLabel"
            @touchstart="onPetPressStart"
            @touchend="onPetPressEnd"
            @touchcancel="onPetPressCancel"
            @mousedown="onPetPressStart"
            @mouseup="onPetPressEnd"
            @mouseleave="onPetPressCancel"
            @keydown="onPetKey"
          >
            <image
              class="page-ai-chat__care-img"
              :src="careImage"
              mode="aspectFit"
              alt=""
              aria-hidden="true"
            />
            <!-- ★ S3 商店：穿戴中的装饰叠在头像上（清单没命中不叠，绝不裂图） -->
            <image
              v-for="layer in wornLayers"
              :key="layer.id"
              class="page-ai-chat__care-layer"
              :src="layer.image"
              mode="aspectFit"
              alt=""
              aria-hidden="true"
            />
          </view>
          <view class="page-ai-chat__care-info">
            <text class="page-ai-chat__care-stage">{{ stageLabel }} · {{ moodLabel }}</text>
            <!-- S1 成长值：圆角槽 + 填充条，形状/颜色双编码，不只靠文字 -->
            <view
              class="page-ai-chat__care-growth"
              :class="{ 'page-ai-chat__care-growth--max': isMaxStage }"
              role="progressbar"
              :aria-label="'成长进度 ' + growthText"
              :aria-valuemin="0"
              :aria-valuemax="100"
              :aria-valuenow="growthPercent"
            >
              <view
                v-if="!isMaxStage"
                class="page-ai-chat__care-growth-fill"
                :style="'width:' + growthPercent + '%'"
              ></view>
            </view>
            <text class="page-ai-chat__care-growth-text">{{ growthText }}</text>
            <text class="page-ai-chat__care-today">今天互动 {{ todayInteractions }} 次</text>
            <text class="page-ai-chat__care-count">{{ petShells }} 铃</text>
            <text class="page-ai-chat__care-hint" aria-live="polite">{{ careHint }}</text>
            <!-- ★ S4 虚弱态常驻提示（配合 sad 形象，不吓唬人） -->
            <text v-if="weakHint" class="page-ai-chat__care-weak" aria-live="polite">{{ weakHint }}</text>
            <!-- ★ S2：把原来只在 aria-label 里的手势写成可见文字（明示入口） -->
            <text class="u-note page-ai-chat__care-tip">长按抚摸 · 6 小时一次</text>
          </view>
        </view>

        <view class="page-ai-chat__care-actions">
          <view
            class="page-ai-chat__care-feed"
            :class="{ 'page-ai-chat__care-feed--off': !canFeed }"
            role="button"
            tabindex="0"
            :aria-disabled="canFeed ? 'false' : 'true'"
            :aria-label="canFeed ? '喂养棉棉，消耗 5 铃' : ('暂不能喂养，' + feedHintText)"
            @click="onFeed"
            @keydown="onFeedKey"
          >{{ feeding ? '喂养中…' : '喂养（-5 铃）' }}</view>
          <text v-if="!canFeed" class="page-ai-chat__care-no">{{ feedHintText }}</text>
          <!-- ★ S4 生宝宝入口：主角 ≥ 棉花糖才可点；铃不够置灰 +「还差 N 铃」 -->
          <view
            class="page-ai-chat__care-feed page-ai-chat__care-birth"
            :class="{ 'page-ai-chat__care-feed--off': birthBtn.disabled }"
            role="button"
            tabindex="0"
            :aria-disabled="birthBtn.disabled ? 'true' : 'false'"
            :aria-label="'生个小宝宝，消耗 30 铃' + (birthBtn.note ? '，' + birthBtn.note : '')"
            @click="onBirth"
            @keydown="onToolKey(onBirth, $event)"
          >{{ birthing ? '生宝宝中…' : birthBtn.label }}</view>
          <text v-if="birthBtn.note" class="page-ai-chat__care-no">{{ birthBtn.note }}</text>
        </view>

        <!-- ── ★ S3 棉铃商店：养成面板内展开，不新开页面 ── -->
        <view class="page-ai-chat__shop">
          <view
            class="page-ai-chat__shop-toggle"
            role="button"
            tabindex="0"
            :aria-expanded="shopOpen ? 'true' : 'false'"
            aria-label="装饰商店，用棉铃买棉棉的帽子围巾和背景"
            @click="toggleShop"
            @keydown="onToolKey(toggleShop, $event)"
          >
            <text>🛍 装饰商店</text>
            <text class="page-ai-chat__shop-balance">🔔 {{ petShells }}</text>
          </view>

          <view v-if="shopOpen" class="page-ai-chat__shop-list">
            <view
              v-if="shopBanner"
              class="page-ai-chat__shop-season"
              role="note"
              aria-label="节日限定商品上架提示"
            >{{ shopBanner }}</view>
            <view
              v-for="item in shopItems"
              :key="item.id"
              class="page-ai-chat__shop-item"
            >
              <view class="page-ai-chat__shop-info">
                <view class="page-ai-chat__shop-name-row">
                  <text class="page-ai-chat__shop-name">{{ item.name }}</text>
                  <text
                    v-if="seasonBadgeOf(item)"
                    class="page-ai-chat__shop-flag"
                    aria-hidden="true"
                  >{{ seasonBadgeOf(item) }}</text>
                </view>
                <text class="page-ai-chat__shop-meta">🔔 {{ item.price }} · {{ rarityLabel(item.rarity) }}</text>
                <text class="page-ai-chat__shop-desc">{{ item.desc }}</text>
                <text
                  v-if="shopBtn(item).note"
                  class="page-ai-chat__shop-note"
                  aria-live="polite"
                >{{ shopBtn(item).note }}</text>
              </view>
              <view
                class="page-ai-chat__shop-btn"
                :class="{
                  'page-ai-chat__shop-btn--off': shopBtn(item).disabled,
                  'page-ai-chat__shop-btn--worn': item.owned && item.equipped,
                }"
                role="button"
                tabindex="0"
                :aria-disabled="shopBtn(item).disabled ? 'true' : 'false'"
                :aria-label="item.name + '，' + shopBtn(item).label"
                @click="onShopTap(item)"
                @keydown="onToolKey(onShopTap, $event)"
              >{{ shopBtn(item).label }}</view>
            </view>
            <text v-if="!shopItems.length" class="page-ai-chat__shop-empty">
              {{ shopBusy ? '商店上架中…' : '商店开小差了，歇会儿再点开' }}
            </text>
          </view>
        </view>
      </view>
    </view>

    <!-- ── 常驻底部：说话 / 拍照 / 打字 ─────────────────────── -->
    <view class="page-ai-chat__composer">
      <view class="page-ai-chat__tools">
        <view
          class="page-ai-chat__tool"
          role="button"
          tabindex="0"
          :aria-label="recording ? ('⏹ 停止 ' + recordTimeText + '，点停止') : '🎙 说话，录音最多 15 秒'"
          @click="onVoice"
          @keydown="onToolKey(onVoice, $event)"
        >{{ recording ? '⏹ 停止 ' + recordTimeText : '🎙 说话' }}</view>
        <view
          class="page-ai-chat__tool"
          role="button"
          tabindex="0"
          aria-label="📷 拍照，或从相册选一张课表"
          @click="onPhoto"
          @keydown="onToolKey(onPhoto, $event)"
        >📷 拍照</view>
        <view
          class="page-ai-chat__tool"
          role="button"
          tabindex="0"
          aria-label="⌨️ 打字输入"
          @click="focusInput"
          @keydown="onToolKey(focusInput, $event)"
        >⌨️ 打字</view>
      </view>

      <view class="page-ai-chat__entry">
        <input
          class="page-ai-chat__input"
          type="text"
          :value="inputText"
          :focus="inputFocus"
          placeholder="说一句要建的课，例如：钢琴课每周六上午十点"
          placeholder-class="page-ai-chat__placeholder"
          aria-label="输入要建的课"
          @input="onInput"
          @confirm="sendText"
        />
        <view
          class="page-ai-chat__send"
          role="button"
          tabindex="0"
          aria-label="发送这句话，生成草案"
          @click="sendText"
          @keydown="onToolKey(sendText, $event)"
        >{{ drafting ? '…' : '发送' }}</view>
      </view>

      <text class="page-ai-chat__status" aria-live="polite">{{ statusText }}</text>
    </view>

    <!--
      ★ S1 阶段进阶仪式：沿用今天页打卡庆祝浮层（page-today__celebrate）同款样式与动画，
      2.2s 自动收回；文案先用固定句（LLM 文案留给 S2）。
    -->
    <view v-if="stageCelebrate" class="page-ai-chat__celebrate u-glass" role="status" aria-live="polite">
      <view class="page-ai-chat__celebrate-icon">🌟</view>
      <view class="page-ai-chat__celebrate-body">
        <text class="page-ai-chat__celebrate-text">{{ stageCelebrate.text }}</text>
        <text class="page-ai-chat__celebrate-sub">成长值 · 继续陪棉棉长大</text>
      </view>
    </view>
  </view>
      <!-- §18：写操作前的 PIN 闸门 -->
      <view v-if="pinPending" class="page-ai-chat__gate" role="dialog" aria-label="写操作前验证 PIN">
        <text class="page-ai-chat__gate-title">先确认是你本人</text>
        <text class="page-ai-chat__gate-desc">{{ pinPending.text }} —— 输入 PIN 后继续。</text>
        <view v-if="pinMembers().length > 1" class="page-ai-chat__gate-members">
          <view
            v-for="m in pinMembers()"
            :key="m.id"
            class="page-ai-chat__gate-member"
            :class="{ 'page-ai-chat__gate-member--on': m.id === pinMemberId }"
            role="button"
            @click="pickPinMember(m.id)"
          >{{ m.name }}</view>
        </view>
        <input class="page-ai-chat__gate-input" type="number" password
               :value="pinInput" placeholder="输入 4 位 PIN" @input="pinInput = $event.detail.value" />
        <text v-if="pinError" class="page-ai-chat__gate-error">{{ pinError }}</text>
        <view class="page-ai-chat__gate-actions">
          <view class="page-ai-chat__gate-btn" role="button" @click="pinPending = null">取消</view>
          <view class="page-ai-chat__gate-btn page-ai-chat__gate-btn--go" role="button" @click="submitPin">
            {{ pinBusy ? '验证中…' : '验证并继续' }}
          </view>
        </view>
      </view>
      <!-- §18：黄/红档确认卡 -->
      <view v-if="confirmPending" class="page-ai-chat__gate" role="dialog" aria-label="确认执行">
        <text class="page-ai-chat__gate-title">{{ confirmPending.tier === 'red' ? '这一步影响较大，请确认' : '确认执行' }}</text>
        <text class="page-ai-chat__gate-desc">{{ confirmPending.preview }}</text>
        <view class="page-ai-chat__gate-actions">
          <view class="page-ai-chat__gate-btn" role="button" @click="confirmPending = null">取消</view>
          <view class="page-ai-chat__gate-btn page-ai-chat__gate-btn--go" role="button" @click="confirmWrite">确认执行</view>
        </view>
      </view>

</template>

<script>
import {
  apiAgentConfirm, apiConfirmIntent, apiDraftIntent, apiGetPetState, apiMe, apiPetAction,
  apiPetBirth, apiPetShopBuy, apiPetShopEquip, apiPetShopUnequip, apiGetPetShop,
  apiTranscribeAudio,
} from '../../api/index.js'
import {
  feedHint, moodLabel as moodName, stageLabel as stageName, PET_BG, PET_BG_BANNER,
  stageImage, stageProgressText,
} from '../../utils/pet-care.js'
import {
  CREATE_ACTION, draftSummary, ensureIdempotencyKey, isDegradedDraft,
  needsSecondConfirm, parseTierFromError, restoreInputOnFailure, tierOfAction,
  needsMember, MEMBER_HINT, editFillText,
  selectableMembers, memberSelected, toggleMember, memberHintText,
  roamSpot, roamDelay, travelMs, moveAction, restAction, facingOf, ocrNotice, degradedReply, replyText,
} from '../../utils/ai-chat-logic.js'
import { fallbackFor, feedbackKindFor, petActionHint, equippedLayers, shopButton, shopItemImage,
  birthButton, hungerHint, petChips, seasonBadge, seasonBanner } from '../../utils/pet-logic.js'
import { PET_ITEM_SLOTS } from '../../constants/pet-assets.js'
import { createFeedbackSink } from '../../utils/pet-suggestions.js'
import { chooseCompressedImageBase64 } from '../../utils/image.js'
import { isRecording, startRecording, stopRecording } from '../../utils/recorder.js'
import { auth, verifyPin } from '../../stores/auth.js'
import { speak, stopSpeaking, isSpeaking, saveTtsSetting, loadTtsSetting, listVoices, loadVoice, saveVoice } from '../../utils/tts.js'

export default {
  name: 'AiChat',
  data() {
    return {
      messages: [],        // 纯内存：不落库、不持久化
      inputText: '',
      inputFocus: false,
      drafting: false,
      thinking: false,         // ★ 等待时的思考状态
      thinkingStyle: 'dots',   // 多套思考动画（dots / wave / paws）
      thinkingIdx: 0,          // ★ 等待语随机索引（computed 有缓存 ⇒ 提前抽好）
      ttsOn: true,             // ★ 朗读开关（默认开，状态记在本地）
      voiceName: '',           // ★ 选中的音色（记本地）
      voices: [],              // ★ 系统可用的中文音色
      showVoicePanel: false,   // 音色选择面板
      pinPending: null,        // §18：写操作前的 PIN 闸门
      pinMemberId: '',         // 以谁的身份操作（PIN 的意义就是确定是谁）
      pinInput: '',
      pinError: '',
      pinBusy: false,
      confirmPending: null,    // §18：黄/红档待确认
      recording: false,
      recordSeconds: 0,
      recordTimer: null,
      transcribing: false,
      context: '',
      scrollTop: 0,
      seq: 0,
      // ── 养成面板（P2）──
      careOpen: false,
      petData: { stage: 'sprout', shells: 0, mood: 'smile', can_feed: false },
      stageCelebrate: null,    // S1 阶段进阶浮层（沿用今天页庆祝浮层样式）
      familyMembers: [],       // 家庭成员（草案卡上做成员 chip 直选）
      roamX: 12,               // 角色在 title 条上的横向位置（百分比，纵向固定）
      roamDur: 1200,           // 本次行程时长（按距离算 ⇒ 不是定值闪现）
      roamFacing: 'right',     // 朝向（向左走就翻过来）
      roamActionName: 'walk',
      tmpMood: '',          // 抚摸/喂养的一次性表情，超时回到服务端情绪
      careHint: '',         // 铃变化等可见反馈（不靠 toast）
      petHopping: false,
      petting: false,
      feeding: false,
      pressedPet: false,
      pressedAt: 0,
      // ── 棉铃商店（S3）──
      shopOpen: false,        // 养成面板内展开（不新开页面）
      shopItems: [],          // 本周上架（含 owned / equipped 标记）
      shopBusy: '',           // 正在操作的商品 id（防重复点击）
      shopSeason: null,       // 当前节日窗口（后端按真实日期给，横幅用）
      // ── 生宝宝 / 多只切换（S4）──
      currentPetId: 'main',   // 当前宠物：所有操作（喂/摸/看状态）都作用于它
      birthing: false,        // 生宝宝请求进行中（防连点）
    }
  },
  computed: {
    /**
     * ★ 2026-12-11 对话页的棉棉表情**跟着对话状态走**（用户原话「形象融合在界面设计里」）：
     *   · 正在想（drafting/转写中）→ 疑惑
     *   · 刚出草案、等用户确认   → 惊讶（"看我排得对不对"）
     *   · 已确认/已保存          → 欢呼
     *   · 抚摸/喂养的一次性表情   → 优先
     *   · 其余                   → 服务端情绪（petData.mood）
     */
    chatMood() {
      if (this.tmpMood) return this.tmpMood
      if (this.drafting || this.transcribing) return 'curious'
      // ★ 不是只看最后一条：确认后最后一条会变成「安排好了」文本气泡，
      //   若只看最后一条就丢了欢呼态。往前找最近一张草案卡，按它的状态定表情。
      for (let i = this.messages.length - 1; i >= 0; i -= 1) {
        const m = this.messages[i]
        if (m.kind === 'draft' && m.card) return m.card.done ? 'celebrate' : 'surprise'
        if (m.kind === 'risk' || m.kind === 'degraded') return 'sad'
        if (m.role === 'user' || m.kind === 'photo') break   // 用户又说话了 → 回到基础情绪
      }
      return (this.petData && this.petData.mood) || 'smile'
    },
    /** ★ 倒序：最新在上（不用往上滚）。正常内容全在对话区（用户二轮反馈）。 */
    reversedMessages() {
      const list = (this.messages || []).slice()
      list.reverse()
      return list
    },

    /** 尾巴靠哪边：气泡甩到左边 ⇒ 尾巴在右下（朝角色）。与 thinkBubbleStyle 同口径。 */
    tailSide() {
      const HERO_W = 390
      const petCx = ((Number(this.roamX) || 12) / 100) * HERO_W + 38
      return petCx > HERO_W / 2 ? 'right' : 'left'
    },

    /**
     * 思考气泡**贴在棉棉侧上方**（用户 2026-12-12：「在侧面或者斜上方显示是不是更加符合卡通形象」）。
     * · 锚点 = 角色中心（roamX% + 角色半宽 38px）
     * · 偏移：角色偏右 → 气泡在**右上**；偏左 → **左上**（别探出屏幕）
     * · 尾巴在气泡下缘**朝向角色**的那一侧（右下 / 左下）
     * · transition 与角色同步（left+top 同源、同 duration、linear）⇒ 真的贴着走
     */
    thinkBubbleStyle() {
      const dur = Number(this.roamDur) || 900
      const rawX = Number(this.roamX) || 12
      const HERO_W = 390            // hero 宽 ≈ 屏宽（H5 手机）
      const PET_HALF = 38          // 角色半宽
      // 角色中心（px）
      const petCx = (rawX / 100) * HERO_W + PET_HALF
      // 角色在右半边 ⇒ 气泡甩到左边（尾巴朝右下）
      const toLeft = petCx > HERO_W / 2
      const side = toLeft ? -84 : 84
      // 气泡中心夹在 [118, 屏宽-118]：气泡半宽最大 ≈120 ⇒ 不出屏
      const cx = Math.min(Math.max(petCx + side, 118), HERO_W - 118)
      // ★ 纵向（**hero 内坐标**，hero 顶 = 页面绿条底 44）：
      //   绿条 ⇒ top ≥ 12（否则钻到绿条底下看不见）
      //   角色顶（hero 内约 55，气泡高 38）⇒ top ≤ 17 才不遮头顶
      //   ⇒ 取 14：气泡 [44+14 .. 44+14+38] = [58..96]？实测角色顶 87 ⇒ 气泡底 96 会压 9px
      //   ⇒ 实测校准：hero 顶 32、气泡 top 需 ≥ 44（绿条底）⇒ hero 内 12；
      //     角色顶 87 ⇒ 气泡底 ≤ 87 ⇒ top ≤ 49 视口 = hero 内 17。取 hero 内 14。
      const dy = 14
      return 'left: ' + Math.round(cx) + 'px; top: ' + dy + 'px;' +
        ' transition-duration: ' + dur + 'ms;'
    },

    /**
     * 思考动画文案：**多套随机**（用户 2026-12-12：「等待语要丰富一些」）。
     * ⚠️ computed 有缓存 ⇒ 随机结果**不能**在这里算，改为 startThinking 时抽好存 data。
     */
    thinkingText() {
      const map = {
        dots: [
          '棉棉正在想…', '让我想想…', '在理一理思路…', '稍等一下下…', '我在认真想哦…',
          '脑袋转呀转…', '让我捋一捋…', '马上就好…', '认真想一下…', '别催我嘛…',
        ],
        wave: [
          '让我看看…', '嗯…我想想看…', '别急，我琢磨琢磨…', '马上就好啦…', '这就来看…',
          '我瞅瞅看…', '等我想想…', '待会儿告诉你…', '咕…想一下…', '正在看呢…',
        ],
        paws: [
          '小爪子扒拉中…', '翻翻小本本…', '唔…在找线索…', '蹬蹬腿，找找看…', '等我扒拉出答案…',
          '爪子动一动…', '翻个页看看…', '一边扒拉一边想…', '找找在哪儿…', '马上就扒拉好…',
        ],
      }
      const arr = map[this.thinkingStyle] || map.dots
      const idx = Number(this.thinkingIdx) || 0
      return arr[idx % arr.length]
    },


    /** 角色位置：**只改 left**（横向）；纵向由 CSS 固定在条底（用户：不用上下）。 */
    roamStyle() {
      return 'left:' + this.roamX + '%; transition-duration:' + this.roamDur + 'ms;'
    },
    memberChips() {
      return selectableMembers(this.familyMembers)
    },
    petChatLabel() {
      return moodName(this.chatMood)
    },
    heroBg() {
      // ★ title 条专用宽幅背景（1024×256，4:1）：旧的是 512 方图，裁成长条会放大到虚
      return PET_BG_BANNER
    },
    heroChar() {
      return stageImage(this.petData.stage, this.chatMood)
    },
    avatarChar() {
      // 每条 AI 消息左侧的小头像（同一个形象贯穿对话，随状态换表情）
      return stageImage(this.petData.stage, this.chatMood)
    },
    stageLabel() {
      return stageName(this.petData.stage)
    },
    moodLabel() {
      return moodName(this.tmpMood || this.petData.mood)
    },
    careImage() {
      const mood = this.tmpMood || this.petData.mood
      // ★ S4 虚弱态：换 sad 形象（复用现有 mood 图，不新素材）；一次性表情优先
      if (!this.tmpMood && this.petData.hunger_state === 'weak') {
        return stageImage(this.petData.stage, 'sad')
      }
      return stageImage(this.petData.stage, mood)
    },
    /** ★ S4 多只切换列表（脏数据在 petChips 里归一）。 */
    petChipsList() {
      return petChips(this.petData && this.petData.pets)
    },
    /** ★ S4 虚弱态常驻提示（不虚弱 = 空串不渲染）。 */
    weakHint() {
      return hungerHint(this.petData)
    },
    /** ★ S4 生宝宝按钮：未成熟/铃不够置灰并带原因。 */
    birthBtn() {
      return birthButton(this.petData)
    },
    /** S1 成长数据全部来自 /api/pet/state，这里只读不另算（不新建事实源）。 */
    growthText() {
      return stageProgressText(this.petData && this.petData.stage_progress)
    },
    growthPercent() {
      const p = this.petData && this.petData.stage_progress
      const n = p ? Number(p.percent) : 0
      return Math.max(0, Math.min(100, isFinite(n) ? n : 0))
    },
    isMaxStage() {
      const p = this.petData && this.petData.stage_progress
      return !!(p && (p.next_threshold === null || p.next_threshold === undefined ||
        Number(p.percent) >= 100))
    },
    todayInteractions() {
      return Math.max(0, Number(this.petData && this.petData.today_interactions) || 0)
    },
    petShells() {
      return Math.max(0, Number(this.petData.shells) || 0)
    },
    /** ★ S3 商店：穿戴中的装饰 → 头像叠图层（清单没命中给不出路径的不叠，绝不裂图）。 */
    wornLayers() {
      return equippedLayers(this.shopItems)
        .map((layer) => {
          const item = this.shopItems.find((it) => it && it.id === layer.id)
          return { id: layer.id, slot: layer.slot, image: shopItemImage(item, PET_ITEM_SLOTS) }
        })
        .filter((layer) => layer.image)
    },
    /** ★ S5 节日横幅：`🎄 圣诞限定上架中（还剩 N 天）`，N 按真实日期算；无节日 → ''。 */
    shopBanner() {
      return seasonBanner(this.shopSeason)
    },
    canFeed() {
      return this.petData.can_feed === true && !this.feeding
    },
    feedHintText() {
      return feedHint(this.petData)
    },
    recordTimeText() {
      const seconds = Math.max(0, Number(this.recordSeconds) || 0)
      return Math.floor(seconds / 60) + ':' + ('0' + (seconds % 60)).slice(-2)
    },
    statusText() {
      if (this.recording) return '正在录音，说完点停止（最多 15 秒）'
      if (this.transcribing) return '正在听…'
      if (this.drafting) return '正在想…'
      return ''
    },
  },
  onLoad(options) {
    // ★ S2 反馈语通道：预置文案先显示，/api/pet/say 回来后按 kind 替换（界面不等）
    this._feedbackSink = createFeedbackSink((text, kind) => this.applyPetFeedback(text, kind))
    this.ttsOn = loadTtsSetting()      // ★ 记住上次的朗读开关
    this.voiceName = loadVoice()        // ★ 记住上次的音色
    const from = (options && options.from) || ''
    if (from === 'classes') {
      this.context = '来自班级页 · 说一句或拍张课表'
      this.pushMessage('ai', 'ai', { text: '想建什么课？说一句，或者拍张课表给我。' })
    }
    // §2.4：打开对话页 = 一次互动（每自然日只给 1 铃，服务端按 kind+日期去重）
    this.reportInteraction('open_chat')
    this.loadPetState()
    this.loadFamilyMembers()
    this.startRoam()
  },
  onUnload() {
    stopSpeaking()                  // ★ 离开页面就停朗读
    if (isRecording()) stopRecording()
    this.clearRecordTimer()
    this.recording = false
    this.clearPetTimers()
    this.stopRoam()
  },
  methods: {
    /* ── 消息流 ─────────────────────────────── */
    pushMessage(role, kind, extra) {
      this.seq += 1
      const msg = Object.assign({ id: this.seq, role: role, kind: kind }, extra || {})
      this.messages.push(msg)
      this.$nextTick(() => { this.scrollTop = 999999 })
      return msg
    },
    isRedCard(card) {
      return !!(card && (card.tier === 'red' || card.warned))
    },
    rowClass(msg) {
      return msg.role === 'me' ? 'page-ai-chat__row--me' : 'page-ai-chat__row--ai'
    },
    onInput(event) {
      this.inputText = event && event.detail ? String(event.detail.value || '') : ''
    },
    focusInput() {
      this.inputFocus = false
      this.$nextTick(() => { this.inputFocus = true })
    },
    onToolKey(action, event) {
      const key = event && event.key
      if (key === 'Enter' || key === ' ' || key === 'Spacebar') {
        if (event && event.preventDefault) event.preventDefault()
        action()
      }
    },
    onDraftKey(action, card, event, extra) {
      const key = event && event.key
      if (key === 'Enter' || key === ' ' || key === 'Spacebar') {
        if (event && event.preventDefault) event.preventDefault()
        // extra 存在时（成员 chip）把成员一起传下去
        if (extra !== undefined && extra !== null) action(card, extra)
        else action(card)
      }
    },
    /**
     * 顶栏返回（★ 2026-12-12：× 按钮删了——和导航栏返回重复）。
     * 没有上一页（直接深链进来）就回今天页；离开页面时 onUnload 会停朗读。
     */
    backTo() {
      stopSpeaking()
      const pages = getCurrentPages()
      if (pages && pages.length > 1) {
        uni.navigateBack()
      } else {
        uni.switchTab({ url: '/pages/today/today' })
      }
    },
    /** 一次性表情：过了时长自动回到服务端情绪，不让 wink/celebrate 永久占位。 */
    flashMood(mood, ms) {
      this.tmpMood = mood
      if (this._moodTimer) clearTimeout(this._moodTimer)
      this._moodTimer = setTimeout(() => {
        this.tmpMood = ''
        this._moodTimer = 0
      }, ms)
    },
    petHop() {
      this.petHopping = true
      if (this._hopTimer) clearTimeout(this._hopTimer)
      this._hopTimer = setTimeout(() => {
        this.petHopping = false
        this._hopTimer = 0
      }, 520)
    },
    applyPetData(data) {
      if (!data || typeof data !== 'object') return
      const prevData = this.petData
      const prevStage = prevData && prevData.stage
      this.petData = Object.assign({}, this.petData, data)
      // 首帧只记基线：老用户回到页面不该因为「上次已经是棉云」而误弹庆祝。
      if (!this._stagePrimed) {
        this._stagePrimed = true
        return
      }
      const nextStage = data.stage || this.petData.stage
      if (nextStage && prevStage && nextStage !== prevStage) {
        this.celebrateStage(nextStage)   // 进阶反馈语在 celebrateStage 里发
        return
      }
      // ★ S2：虚弱 / 重生按前后状态推断，预置文案先显示再让 LLM 替换
      const kind = feedbackKindFor(prevData, data)
      if (kind === 'weak' || kind === 'rebirth') {
        this.careHint = fallbackFor(kind)
        if (this._feedbackSink) this._feedbackSink.fire(kind, fallbackFor(kind))
      }
    },
    /** 按 kind 把反馈文案写到对应位置（进阶写庆祝浮层，其余写养成面板提示）。 */
    applyPetFeedback(text, kind) {
      if (String(kind || '') === 'evolve' && this.stageCelebrate) {
        this.stageCelebrate = Object.assign({}, this.stageCelebrate, { text: text })
      } else {
        this.careHint = text
      }
    },
    /** S1 阶段进阶：沿用今天页庆祝浮层（样式/动画/2.2s 收回），文案 S2 再换成 LLM 生成。 */
    celebrateStage(stage) {
      const fallback = '棉棉长大啦！现在是 ' + stageName(stage)
      this.stageCelebrate = {
        key: Date.now(),
        text: fallback,
      }
      // ★ S2：先显示预置，LLM 回来后替换浮层文案（不许让界面等）
      if (this._feedbackSink) this._feedbackSink.fire('evolve', fallback)
      if (this._stageTimer) clearTimeout(this._stageTimer)
      this._stageTimer = setTimeout(() => {
        this.stageCelebrate = null
        this._stageTimer = 0
      }, 2200)
    },
    /** 静默读状态：失败保持上一次值，不弹错、不转圈。★ S4：读当前宠物。 */
    loadPetState() {
      return apiGetPetState({ pet_id: this.currentPetId })
        .then((res) => this.applyPetData(res && res.data))
        .catch(() => {})
    },
    /** ★ S4 切换当前宠物：点头像切谁，喂/摸/生宝宝都作用于它。 */
    switchPet(petId) {
      const pid = String(petId || 'main')
      if (!pid || pid === this.currentPetId) return
      this.currentPetId = pid
      // 换宠物重置基线：不让上一只的阶段/代数在这里误触发进阶/重生浮层
      this._stagePrimed = false
      this.careHint = ''
      this.loadPetState()
    },
    /** ★ S4 生宝宝：30 铃；不满足条件置灰但点了必须给原因（不许没反应）。 */
    onBirth() {
      if (this.birthing) return
      if (this.birthBtn.disabled) {
        this.careHint = this.birthBtn.note || '还不能生宝宝'
        return
      }
      this.birthing = true
      this.careHint = '棉棉在准备迎接宝宝…'
      return apiPetBirth({ pet_id: this.currentPetId })
        .then((res) => {
          const data = res && res.data ? res.data : {}
          if (data.shells !== undefined && data.shells !== null) {
            this.applyPetData({ shells: data.shells })   // 铃数字立刻可见
          }
          this.careHint = String(data.message || '棉棉宝宝出生啦')
          return this.loadPetState()                     // 宝宝出现在切换条里
        })
        .catch((err) => {
          // 后端 error 原文（如「还差 N 铃」）直接进面板提示，不弹 toast
          this.careHint = (err && err.message) || '没生出来，歇会儿再试'
        })
        .finally(() => { this.birthing = false })
    },
    /** 家庭成员名单：草案卡上做成员 chip 直选（家长不是上课对象，后端过滤）。 */
    loadFamilyMembers() {
      return apiMe()
        .then((res) => {
          const members = res && res.members ? res.members : []
          this.familyMembers = selectableMembers(members)
        })
        .catch(() => { this.familyMembers = [] })
    },
    /** ★ 自由游走：随机落点 + 随机动作 + 随机间隔（不是固定轨迹、不是固定节奏）。 */
    startRoam() {
      this.stopRoam()
      this.stepRoam()
    },
    stopRoam() {
      if (this._roamTimer) clearTimeout(this._roamTimer)
      this._roamTimer = 0
    },
    async stepRoam() {
      this.stopRoam()
      const from = this.roamX
      const spot = roamSpot()
      const dur = travelMs(from, spot.x)
      this.roamFacing = facingOf(from, spot.x)
      this.roamDur = dur
      this.roamX = spot.x
      // 途中：按距离决定"走"还是"跑"（动作与位移匹配才不像贴图滑行）
      this.roamActionName = moveAction(from, spot.x)
      await new Promise((res) => setTimeout(res, dur))
      if (this.roamStopped) return
      // 到位：停下来歇会儿（飘/发呆/小跳），再随机等一会儿才走下一趟
      this.roamActionName = restAction(this.roamActionName)
      this._roamTimer = setTimeout(() => {
        this._roamTimer = 0
        if (!this.roamStopped) this.stepRoam()
      }, roamDelay())
    },
    /** 模板里**不能直接调模块函数**（Vue 模板只认组件属性）⇒ 这两个是组件方法壳。 */
    chipHint(card) {
      const ids = (card && card.draft && card.draft.enrolledIds) || []
      return memberHintText(ids.length)
    },
    isChipOn(card, member) {
      return memberSelected(card, member && member.id)
    },
    /** 点成员 chip：切入选中集合（纯函数判定在 ai-chat-logic.js）。 */
    toggleMemberChip(card, member) {
      if (!card || !member || card.busy || card.done) return
      const draft = card.draft || {}
      const next = toggleMember(draft.enrolledIds || [], member.id)
      // Vue3 响应式：整体换掉 draft 再换回 card，保证视图更新
      card.draft = Object.assign({}, draft, { enrolledIds: next })
      card.error = ''
    },
    /** 静默上报互动：confirm 带草案幂等键，避免重试重复给铃。★ S4：作用于当前宠物。 */
    reportInteraction(kind, dedupKey) {
      const body = dedupKey
        ? { kind: kind, dedup_key: dedupKey, pet_id: this.currentPetId }
        : { kind: kind, pet_id: this.currentPetId }
      return apiPetAction(body)
        .then((res) => {
          this.applyPetData(res && res.data)
          return res
        })
        .catch(() => null)
    },
    toggleCare() {
      this.careOpen = !this.careOpen
      if (this.careOpen) {
        this.loadPetState()
        // ★ S3：顺带刷商店（静默），拿到 equipped 标记好给头像叠装饰
        this.loadShop()
      }
    },
    onCareKey(event) {
      const key = event && event.key
      if (key === 'Enter' || key === ' ' || key === 'Spacebar') {
        if (event && event.preventDefault) event.preventDefault()
        this.toggleCare()
      }
    },
    onPetPressStart() {
      if (this.petting || this.pressedPet) return
      this.pressedPet = true
      this.pressedAt = Date.now()
      if (this._pressTimer) clearTimeout(this._pressTimer)
      this._pressTimer = setTimeout(() => {
        if (!this.pressedPet) return
        this.pressedPet = false
        this._pressTimer = 0
        this.doPet()
      }, 400)
    },
    onPetPressEnd() {
      if (!this.pressedPet) return
      const held = Date.now() - this.pressedAt
      this.pressedPet = false
      if (this._pressTimer) { clearTimeout(this._pressTimer); this._pressTimer = 0 }
      // 本页没有「短按进对话页」的动作（已经在这里了）→ 短按也记一次抚摸。
      // 长按的 400ms 定时器已经发过 doPet，这里不会再重复发。
      if (held < 400) this.doPet()
    },
    onPetPressCancel() {
      this.pressedPet = false
      if (this._pressTimer) { clearTimeout(this._pressTimer); this._pressTimer = 0 }
    },
    onPetKey(event) {
      const key = event && event.key
      if (key === 'Enter' || key === ' ' || key === 'Spacebar') {
        if (event && event.preventDefault) event.preventDefault()
        this.doPet()
      }
    },
    doPet() {
      if (this.petting) return            // 请求进行中防连点
      this.petting = true
      this.petHop()
      this.flashMood('surprise', 1600)     // ★ 2026-12-13：抚摸换 surprise（受宠若惊）
                                          //   原来用 happy，但 happy 是「今日有互动」的常态表情，
                                          //   摸一下和没摸长得一样 ⇒ 抚摸的即时反馈看不出来。
                                          //   surprise 专门表示「刚被碰到」。
      this.careHint = fallbackFor('pet')   // 预置文案立刻显示，不等 LLM
      return apiPetAction({ kind: 'pet', pet_id: this.currentPetId })
        .then((res) => {
          const data = res && res.data
          this.applyPetData(data)
          // 给铃 +1 / 6 小时窗口原因先显示，随后 say 接口回来再替换成 LLM 文案
          if (this._feedbackSink) this._feedbackSink.fire('pet', petActionHint(data))
          else this.careHint = petActionHint(data)
          this.petHop()                    // 铃变化可见：数字 + 棉棉动一下
        })
        .catch(() => {
          this.careHint = ''               // 故障不可见：不弹 toast
        })
        .finally(() => { this.petting = false })  // 失败也恢复，绝不永久灰
    },
    onFeed() {
      if (this.feeding) return             // 请求进行中防连点
      if (!this.canFeed) {
        this.careHint = this.feedHintText  // 不可喂必须有说明，不许点了没反应
        return
      }
      this.feeding = true
      this.flashMood('celebrate', 2000)
      this.careHint = fallbackFor('feed')  // 预置文案立刻显示，不等 LLM
      return apiPetAction({ kind: 'feed', pet_id: this.currentPetId })
        .then((res) => {
          const data = res && res.data
          this.applyPetData(data)
          if (data && data.gained < 0) {
            this.petHop()
            if (this._feedbackSink) this._feedbackSink.fire('feed', '棉棉吃饱了，-5 铃')
            else this.careHint = '棉棉吃饱了，-5 铃'
          } else if (this._feedbackSink) {
            this._feedbackSink.fire('feed', (data && data.message) || fallbackFor('feed'))
          } else {
            this.careHint = (data && data.message) || ''
          }
        })
        .catch(() => {
          this.careHint = ''
        })
        .finally(() => { this.feeding = false })
    },
    onFeedKey(event) {
      const key = event && event.key
      if (key === 'Enter' || key === ' ' || key === 'Spacebar') {
        if (event && event.preventDefault) event.preventDefault()
        this.onFeed()
      }
    },

    /* ── 棉铃商店（S3）：只出不进，买只扣铃 ── */
    /** 稀有度中文：脏值回落「常见」。 */
    rarityLabel(rarity) {
      const label = String(rarity || '').trim().toLowerCase()
      return ({
        common: '常见', uncommon: '少见', rare: '稀有',
        epic: '史诗', legendary: '传说',
      })[label] || '常见'
    },
    /** 按钮状态壳：模板不能直接调模块函数（Vue 模板只认组件属性）。 */
    shopBtn(item) {
      return shopButton(item, this.petShells)
    },
    /** 静默读商店：失败保持空列表，不弹错、不转圈。 */
    loadShop() {
      return apiGetPetShop()
        .then((res) => {
          const items = res && res.data && res.data.items
          this.shopItems = Array.isArray(items) ? items : []
          const season = res && res.data && res.data.season
          this.shopSeason = season && season.tag ? season : null
        })
        .catch(() => {})
    },
    /** 模板壳：节日商品徽标（emoji，非节日返回空不渲染）。 */
    seasonBadgeOf(item) {
      return seasonBadge(item)
    },
    toggleShop() {
      this.shopOpen = !this.shopOpen
      if (this.shopOpen) this.loadShop()
    },
    /** 一行一个动作：没买→买；买了没穿→穿；穿着中→脱下。置灰不响应。 */
    onShopTap(item) {
      const btn = this.shopBtn(item)
      if (!item || btn.disabled || this.shopBusy) return
      if (item.owned) {
        if (item.equipped) this.shopUnequip(item)
        else this.shopEquip(item)
      } else {
        this.shopBuy(item)
      }
    },
    shopBuy(item) {
      this.shopBusy = item.id
      return apiPetShopBuy({ item_id: item.id })
        .then((res) => {
          const data = res && res.data ? res.data : {}
          if (data.shells !== undefined && data.shells !== null) {
            this.applyPetData({ shells: data.shells })   // 铃数字立刻可见
          }
          this.careHint = String(data.message || '买好了')
          return this.loadShop()
        })
        .catch((err) => {
          // 后端 error 原文（如「还差 N 铃」）直接进面板提示，不弹 toast
          this.careHint = (err && err.message) || '没买成，歇会儿再试'
        })
        .finally(() => { this.shopBusy = '' })
    },
    shopEquip(item) {
      this.shopBusy = item.id
      return apiPetShopEquip({ item_id: item.id, slot: item.slot })
        .then(() => {
          this.careHint = '棉棉换上了「' + (item.name || '新装扮') + '」'
          return this.loadShop()
        })
        .catch((err) => {
          this.careHint = (err && err.message) || '没穿上，歇会儿再试'
        })
        .finally(() => { this.shopBusy = '' })
    },
    shopUnequip(item) {
      this.shopBusy = item.id
      return apiPetShopUnequip({ slot: item.equipped })
        .then(() => {
          this.careHint = '「' + (item.name || '装扮') + '」收回了衣柜'
          return this.loadShop()
        })
        .catch((err) => {
          this.careHint = (err && err.message) || '没脱下，歇会儿再试'
        })
        .finally(() => { this.shopBusy = '' })
    },

    /* ── 打字 ───────────────────────────────── */
    sendText() {
      this.interruptSpeech()      // ★ 发消息先打断朗读
      if (this.drafting || this.recording || this.transcribing) return
      const text = String(this.inputText || '').trim()
      if (!text) return
      this.inputText = ''
      this.pushMessage('me', 'text', { text: text })
      this.requestDraft({ text: text }, text)
      this.focusBack()           // ★ 焦点自动回到输入框
    },

    /* ── 拍照 → 压缩 → base64 → 草案 ─────────── */
    async onPhoto() {
      this.interruptSpeech()      // ★ 拍照也打断朗读
      if (this.drafting) return
      const picked = await chooseCompressedImageBase64()
      if (!picked || !picked.base64) return   // 取消/失败静默，打字照常
      this.pushMessage('me', 'photo', { path: picked.path, text: '一张照片' })
      this.requestDraft({ image_base64: picked.base64 }, '')
    },

    /* ── 说话 → 转写回填输入框（不自动发） ────── */
    onVoice() {
      this.interruptSpeech()      // ★ 按说话也打断朗读
      if (this.recording) {
        stopRecording()
        return
      }
      if (this.transcribing || this.drafting) return
      this.recordSeconds = 0
      this.clearRecordTimer()
      const startedAt = Date.now()
      this.recording = true
      this.recordTimer = setInterval(() => {
        this.recordSeconds = Math.floor((Date.now() - startedAt) / 1000)
      }, 250)
      startRecording({
        maxSeconds: 15,
        onStop: (filePath) => {
          this.clearRecordTimer()
          this.recording = false
          this.recordSeconds = 0
          this.uploadTranscription(filePath)
        },
        onError: () => {
          // H5 录音权限被拒：静默收起，输入框保持原样
          this.clearRecordTimer()
          this.recording = false
          this.recordSeconds = 0
        },
      })
    },
    /** §19 有限记忆：最近 8 轮文字对话（用户/助手严格交替，不长期存）。 */
    recentHistory() {
      const out = []
      const msgs = this.messages || []
      for (let i = Math.max(0, msgs.length - 8); i < msgs.length; i += 1) {
        const m = msgs[i]
        const text = String((m && m.text) || '').trim().slice(0, 500)
        if (!text) continue
        const role = m.role === 'me' ? 'user' : 'assistant'
        if (out.length && out[out.length - 1].role === role) {
          out[out.length - 1].text += '\n' + text   // 合并同角色 ⇒ 保证严格交替
        } else {
          out.push({ role: role, text: text })
        }
      }
      return out
    },

    /* ── ★ 2026-12-12：朗读开关 + 思考状态 + 打断 + 自动聚焦 ── */
    toggleTts() {
      this.ttsOn = !this.ttsOn
      saveTtsSetting(this.ttsOn)
      if (!this.ttsOn) stopSpeaking()
    },

    /** 长按喇叭 → 打开音色面板（列出系统中文音色）。 */
    openVoicePanel() {
      this.voices = listVoices()
      this.voiceName = loadVoice()
      this.showVoicePanel = true
      // Chrome 首次 getVoices() 可能为空，voiceschanged 之后才有 → 补一次
      if (!this.voices.length && typeof window !== 'undefined' &&
          window.speechSynthesis && typeof window.speechSynthesis.addEventListener === 'function') {
        const once = () => {
          window.speechSynthesis.removeEventListener('voiceschanged', once)
          this.voices = listVoices()
        }
        window.speechSynthesis.addEventListener('voiceschanged', once)
      }
    },

    /** 选音色：试听一下并记住（下次朗读就用它）。 */
    pickVoice(v) {
      if (!v) return
      this.voiceName = v.name
      saveVoice(v.name)
      speak('你好，我是棉棉', { voice: v.name })
    },

    /** 开始思考：多套动画随机挑一套（减少等待枯燥）。 */
    startThinking() {
      const styles = ['dots', 'wave', 'paws']
      this.thinkingStyle = styles[Math.floor(Math.random() * styles.length)]
      this.thinkingIdx = Math.floor(Math.random() * 30)   // ★ 每条等待语都换一句
      this.thinking = true
    },

    stopThinking() {
      this.thinking = false
    },

    /** 任何主动操作都打断朗读（用户原话：点说话/发送/拍照/关喇叭/关界面都要能打断）。 */
    interruptSpeech() {
      if (isSpeaking()) stopSpeaking()
    },

    /** 读完（或不读）后把焦点还回输入框（用户原话：「每次都要点击输入框」）。 */
    focusBack() {
      this.inputFocus = false
      this.$nextTick(() => { this.inputFocus = true })
    },


    /* ── §18：写操作前的 PIN 闸门 ────────────────── */
    /** 可用 PIN 的成员（没设 PIN 的成员不能用来证明身份）。 */
    pinMembers() {
      const list = (auth.members || []).filter((m) => m && m.has_default_pin)
      return list.length ? list : (auth.members || [])
    },
    defaultPinMemberId() {
      const cur = String(auth.currentMemberId || '')
      if (cur && this.pinMembers().some((m) => m.id === cur)) return cur
      const list = this.pinMembers()
      return list.length ? list[0].id : ''
    },
    pickPinMember(id) {
      this.pinMemberId = id
    },
    async submitPin() {
      if (!this.pinPending || this.pinBusy) return
      const pin = String(this.pinInput || '').trim()
      if (pin.length < 4) { this.pinError = 'PIN 至少 4 位'; return }
      this.pinBusy = true
      this.pinError = ''
      try {
        const memberId = this.pinMemberId || this.defaultPinMemberId()
        if (!memberId) { this.pinError = '这个家里还没有人设置 PIN，先在「我是谁」里设一个'; return }
        await verifyPin(memberId, pin)
        const pending = this.pinPending
        this.pinPending = null
        this.pinInput = ''
        this.pushMessage('me', 'text', { text: '（已验 PIN）' })
        // 带着新的 PIN 票**重发用户原话**（不是后端的提示语）
        const again = pending.original || pending.text
        await this.requestDraft({ text: again }, again)
      } catch (err) {
        this.pinError = (err && err.message) ? err.message : 'PIN 不对'
        this.pinInput = ''
      } finally {
        this.pinBusy = false
      }
    },

    /** 黄/红档：用户点「确认执行」才真写库（幂等键）。 */
    async confirmWrite() {
      if (!this.confirmPending) return
      const p = this.confirmPending
      this.confirmPending = null
      try {
        const key = ensureIdempotencyKey({ idempotencyKey: '', pending: p.pending, args: p.args })
        const res = await apiAgentConfirm({
          action: p.pending, args: p.args, confirm: true,
          idempotency_key: key.idempotencyKey || key,
        }, auth.pinToken || '')
        this.pushMessage('ai', 'text', { text: '已执行：' + (res && res.result ? String(res.result).slice(0, 80) : '完成') })
      } catch (err) {
        this.pushMessage('ai', 'degraded', { text: '这次没执行成功：' + ((err && err.message) || '写操作失败') })
      }
    },


    /** 离页清掉一次性表情/轻跳/按压/进阶浮层定时器（onUnload 已在调，原缺实现）。 */
    clearPetTimers() {
      if (this._moodTimer) clearTimeout(this._moodTimer)
      if (this._hopTimer) clearTimeout(this._hopTimer)
      if (this._pressTimer) clearTimeout(this._pressTimer)
      if (this._stageTimer) clearTimeout(this._stageTimer)
      this._moodTimer = 0
      this._hopTimer = 0
      this._pressTimer = 0
      this._stageTimer = 0
    },
    clearRecordTimer() {
      if (this.recordTimer) {
        clearInterval(this.recordTimer)
        this.recordTimer = null
      }
    },
    async uploadTranscription(filePath) {
      if (!filePath) return
      this.transcribing = true
      try {
        const result = await apiTranscribeAudio(filePath)
        if (result && result.text) {
          this.inputText = result.text   // 静默回填，用户可改，不自动生成草案
        } else {
          this.pushMessage('ai', 'degraded', { text: '我没听清，再说一次？' })
        }
      } catch (err) {
        this.pushMessage('ai', 'degraded', { text: '我没听清，再说一次？' })
      } finally {
        // 无论成败都恢复可点（只在成功分支恢复 = 失败后永久灰）
        this.transcribing = false
      }
    },

    /* ── 草案：AI 只读不写 ───────────────────── */
    async requestDraft(body, originalText) {
      this.drafting = true
      this.startThinking()          // ★ 显示思考状态
      try {
        const data = await apiDraftIntent(
          Object.assign({}, body, { history: this.recentHistory() }),
          auth.pinToken || '')
        const draft = data && data.draft
        this.stopThinking()          // ★ 拿到结果就停思考
        // ★ §18：写操作前必须先验 PIN（有票用票身份；没票弹窗）
        //   —— 注意这两段要在 `if (reply)` **之外**：need_pin 时 reply 为空，
        //   塞在里面就永远走不到（我踩过）。
        if (draft && draft.action === 'need_pin') {
          this.pinPending = {
            pending: draft.pending,
            args: draft.pending_args || {},
            text: draft.reply,
            original: originalText || '',      // ★ 重发要用**用户原话**，不是后端那句提示
          }
          this.pinInput = ''
          this.pinError = ''
          this.pinMemberId = this.defaultPinMemberId()
          return
        }
        if (draft && draft.action === 'confirm') {
          this.confirmPending = { pending: draft.pending, args: draft.pending_args || {},
                                  tier: draft.tier || 'yellow', preview: draft.reply }
          return
        }
        // ★ §15 LLM 优先：模型回话（action=reply）⇒ 直接显示它的话，不出草案卡
        const reply = replyText(draft)
        if (reply && this.ttsOn) { speak(reply, { voice: this.voiceName }) }   // ★ 自动朗读（用选中的音色）
        if (reply) {
          this.pushMessage('ai', 'text', { text: reply })
          return
        }
        // §14B：图片先 OCR 再判意图 —— **不是课表就只念原文，绝不建卡/写库**
        const notice = ocrNotice(draft)
        if (notice) this.pushMessage('ai', 'text', { text: notice })
        const ocrIntent = draft && draft.intent
        if (ocrIntent === 'read_text' || ocrIntent === 'unreadable') return

        if (isDegradedDraft(draft)) {
          this.pushMessage('ai', 'degraded', { text: degradedReply('text') })
          this.inputText = restoreInputOnFailure(this.inputText, originalText)
          return
        }
        const card = {
          draft: draft,
          summary: draftSummary(draft),
          idempotencyKey: '',
          tier: tierOfAction(CREATE_ACTION, (draft.slots || []).length),
          warned: false,
          busy: false,
          done: false,
          error: '',          // 确认失败/缺成员的可见原因（不许静默）
        }
        // 每次执行一个稳定的 key：这张卡重试沿用同一个，绝不每次点击换 key
        ensureIdempotencyKey(card)
        this.pushMessage('ai', 'draft', { text: '好，我排成这样：', card: card })
      } catch (err) {
        // 故障不可见：不出 5xx、不弹 toast、输入框内容不丢
        this.pushMessage('ai', 'degraded', { text: degradedReply('text') })
        this.inputText = restoreInputOnFailure(this.inputText, originalText)
      } finally {
        this.drafting = false
        this.stopThinking()          // ★ 兜底停思考
      }
    },

    /** 「改一下」：把草案复述放回输入框，撤掉这张卡，让用户自己改完再发。 */
    onEdit(card) {
      if (!card || card.busy || card.done) return
      // 回填**可再解析的自然语序**（不是给人看的「· 」摘要串），删卡是为了避免旧卡与新描述并存
      this.inputText = editFillText(card)
      this.messages = this.messages.filter((msg) => !msg.card || msg.card !== card)
      this.focusInput()
    },

    /**
     * 「就这样」：只有这里会带 confirm:true。
     * 红档第一次点只取服务端预览 tier/preview 并在卡上出风险行，第二次点才真执行。
     */
    async onConfirm(card) {
      if (!card || card.busy || card.done) return
      /*
       * ★ 2026-12-11 修「点了没反应」：规则层/模型层给出的草案经常没有成员
       *   （enrolledIds 为空），后端必然返回 E_NO_MEMBER「至少选择一名成员」，
       *   而原来的 catch 是静默的 ⇒ 用户点「就这样」界面毫无反应，还不知道为什么。
       *   ⇒ 没成员就**当场告诉他去哪儿补**（不白跑一次网络），其它错误也一律回显。
       */
      if (needsMember(card)) {
        card.error = MEMBER_HINT
        this.inputText = editFillText(card)
        this.focusInput()
        return
      }
      card.error = ''
      card.busy = true
      try {
        const affected = Math.max(1, (card.draft.slots || []).length)
        const localTier = tierOfAction(CREATE_ACTION, affected)
        if (needsSecondConfirm(localTier, card.warned)) {
          try {
            // 预览请求按服务端契约必然 400 E_NEEDS_CONFIRM；错误原文带权威 tier
            await apiConfirmIntent({
              action: CREATE_ACTION,
              draft: card.draft,
              confirm: false,
              idempotency_key: card.idempotencyKey,
            })
          } catch (err) {
            card.tier = parseTierFromError(err) || localTier
          }
          card.warned = true
          this.pushMessage('ai', 'risk', { text: '这一步不可撤销，请再确认一次' })
          return
        }
        await apiConfirmIntent({
          action: CREATE_ACTION,
          draft: card.draft,
          confirm: true,
          idempotency_key: card.idempotencyKey,
        })
        card.done = true
        // §2.4：确认草案 = 一次互动 + 1 铃；按草案幂等键去重，失败静默不影响主链路
        this.reportInteraction('confirm', card.idempotencyKey)
        this.pushMessage('ai', 'ai', { text: '安排好了，去班级页就能看到。' })
      } catch (err) {
        // ★ 不再静默：卡保留（key 不变可重试），但**一定要把原因显示出来**
        const msg = (err && (err.message || err.error)) ? String(err.message || err.error) : ''
        card.error = msg ? msg.slice(0, 80) : '保存失败，请再点一次试试'
      } finally {
        card.busy = false
      }
    },
  },
}
</script>

<style scoped>
.page-ai-chat__hero {
  position: relative;
  min-height: 116px;      /* 给游走的棉棉留出活动空间 */
  padding-right: 44px;   /* 给 × 退出按钮留位 */
}

/* ── 对话页 title 条（★ 用户两轮原话）：
     「AI界面的顶部title的背景就应该是背景图，它在那一条左右运动-跑跳走，或者飘来飘去
       （不用上下）」「现在是带着背景移动，很不合理」
     ⇒ 背景图**铺满整条 title**（静止，不跟着角色跑）；角色**单独在条上左右活动**。 ── */
.page-ai-chat__hero {
  position: relative;
  min-height: 156px;         /* title 条高度：给角色一条横向跑道
                                ★ 加高到 156：绿条(44) + 思考气泡(38+间距) + 角色(98) 才排得下，
                                  否则气泡必然压住角色头顶（用户「气泡太高了，看不见了」） */
  padding-right: 44px;       /* 给 × 退出按钮留位 */
  overflow: hidden;           /* 背景与角色都不许溢出条 */
  border-radius: var(--cc-r-lg);
}

/* 背景图：铺满整条 title（静止） */
.page-ai-chat__hero-bg {
  position: absolute;
  top: 0;
  left: 0;
  z-index: 0;
  width: 100%;
  height: 100%;
}

/* 角色：只带形象（透明底），**横向**在条上移动，纵向固定（站在草地线上）
   宽幅背景 1024×256 的地平线在 ~58% 高度 ⇒ 草地占下 42% ⇒ 角色脚底落在条底往上 6% */
.page-ai-chat__hero-pet {
  position: absolute;
  bottom: 2%;
  z-index: 1;
  width: 76px;
  height: 98px;
  pointer-events: none;       /* 游走中不可点（避免误触）；真交互在下方养成面板 */
  /* ★ 匀速（linear）+ 时长按距离（JS 下发）：前猛后缓的 ease 曲线看着就是"啪一下瞬移" */
  transition: left 1.2s linear;
}

/* 接触阴影：紧贴脚底的小深影 + 外围柔晕（一个元素两层效果，不靠伪元素，
   免得在小程序端不渲染）。棉棉本身是没腿的棉花团 ⇒ 影子要够实才有"站在草地上"的重量。 */
.page-ai-chat__hero-shadow {
  position: absolute;
  left: 50%;
  bottom: 1px;
  width: 40px;
  height: 9px;
  margin-left: -20px;
  border-radius: 50%;
  background-color: rgba(34, 48, 28, 0.5);
  box-shadow: 0 0 9px 4px rgba(34, 48, 28, 0.22);
  filter: blur(1.6px);
}

/* 朝向：向左走整体水平翻转（在容器上翻，不和子元素的位移动画打架） */
.page-ai-chat__hero-pet--face-left {
  transform: scaleX(-1);
}

/* ★ 文字必须抬到背景图之上：背景 absolute(z-index:0) 会盖住静态定位的兄弟 */
.page-ai-chat__hero .u-hero__text {
  position: relative;
  z-index: 2;
}

.page-ai-chat__hero-char {
  display: block;
  width: 100%;
  height: 100%;
}

/* ── 四种动作轮换（跑 / 跳 / 走 / 飘）—— 位置只左右动，动作自己演 ── */
.page-ai-chat__hero-pet--run .page-ai-chat__hero-char {
  animation: cc-chat-run 260ms linear infinite;
}
.page-ai-chat__hero-pet--jump .page-ai-chat__hero-char {
  animation: cc-chat-jump 760ms var(--cc-ease) infinite;
}
.page-ai-chat__hero-pet--walk .page-ai-chat__hero-char {
  animation: cc-chat-walk 620ms var(--cc-ease) infinite;
}
.page-ai-chat__hero-pet--float .page-ai-chat__hero-char {
  animation: cc-chat-float 2600ms var(--cc-ease) infinite;
}

@keyframes cc-chat-run {
  0%, 100% { transform: translateY(0) rotate(-2deg); }
  50%      { transform: translateY(-4px) rotate(2deg); }
}
@keyframes cc-chat-jump {
  0%   { transform: translateY(0) scaleY(0.94); }
  25%  { transform: translateY(-16px) scaleY(1.04); }
  55%  { transform: translateY(0) scaleY(0.98); }
  70%  { transform: translateY(-4px) scaleY(1.01); }
  100% { transform: translateY(0) scaleY(1); }
}
@keyframes cc-chat-walk {
  0%, 100% { transform: translateY(0) rotate(-1deg); }
  50%      { transform: translateY(-2px) rotate(1deg); }
}
@keyframes cc-chat-float {
  0%, 100% { transform: translateY(0) rotate(-1.5deg); }
  50%      { transform: translateY(-7px) rotate(1.5deg); }
}



.page-ai-chat__context {
  display: block;
  margin-top: var(--cc-s-1);
  font-size: var(--cc-fs-note);
  color: var(--cc-text-2);
}

/* 对话流：不画外框，靠留白和气泡层次，避免 SaaS 卡片堆砌 */
/* ── ★ 2026-12-12 用户原话：「AI助手动画区域固定顶部，输入区域固定到底部，
     只有中间部分可以滚动」⇒ 根容器做三段固定布局。 ── */
.page-ai-chat {
  position: relative;
  /* ★ 不要用 100vh：uni-app 的页面体已经扣掉了导航栏/标签栏，
     再用 100vh 会多出 44px ⇒ 内容盒没有剩余空间，中间段就撑不开。
     作为 uni-page-body 的 flex 子项自适应高度即可。 */
  /* 高度 = 视口 − 导航栏（--window-top，uni-app 提供）− 底部栏 */
  height: calc(100dvh - var(--window-top, 44px) - var(--window-bottom, 0px));
  min-height: 0;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.page-ai-chat__hero {
  flex: 0 0 auto;
}

.page-ai-chat__stream {
  flex: 1 1 auto;
  min-height: 0;                 /* ★ flex 子项要能收缩，否则撑破固定布局 */
  width: 100%;
  box-sizing: border-box;
  padding: var(--cc-s-3) var(--cc-s-3) var(--cc-s-2);
}

/* ── 标题行（AI 助手 + 小喇叭）── */
.page-ai-chat__title-row {
  display: flex;
  align-items: center;
  gap: var(--cc-s-2);
}

/* ── ★ 最顶部绿色条（H5 自绘导航栏：返回 + 标题 + 小喇叭）──────────
   用户原话「我说的小喇叭放到顶部是最顶部的绿色区域」。
   pages.json 里本页 h5.titleNView=false 关掉原生条，用同色 --cc-primary 自绘。 */
.page-ai-chat__navbar {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  height: 44px;
  margin: calc(var(--cc-s-3) * -1) calc(var(--cc-s-3) * -1) 0;
  padding: 0 var(--cc-s-1);
  background-color: var(--cc-primary);
  color: #fff;
  position: relative;
  z-index: 6;
}

.page-ai-chat__navbar-back {
  display: flex;
  align-items: center;
  justify-content: center;
  width: var(--cc-tap-md);
  height: var(--cc-tap-md);
  font-size: 26px;
  line-height: 1;
  color: #fff;
}

.page-ai-chat__navbar-title {
  flex: 1;
  text-align: center;
  font-size: var(--cc-fs-body);
  font-weight: 600;
  color: #fff;
}

.page-ai-chat__navbar-speaker {
  display: flex;
  align-items: center;
  justify-content: center;
  width: var(--cc-tap-md);
  height: var(--cc-tap-md);
  font-size: var(--cc-fs-lead);
  line-height: 1;
  border-radius: 50%;
}

.page-ai-chat__navbar-speaker--off {
  opacity: 0.6;
}

.page-ai-chat__navbar-gear {
  display: flex;
  align-items: center;
  justify-content: center;
  width: var(--cc-tap-md);
  height: var(--cc-tap-md);
  font-size: 17px;
  line-height: 1;
  color: #fff;
  opacity: 0.9;
}

/* ── ★ 棉棉头顶卡通思考气泡（带小尾巴，跟着角色走）──────────────
   用户原话「让我看看等这些等待信息可以在棉花旁边用卡通的对话框显示
   （就是卡通游戏那种）；正常内容还是正常在对话区」 */
/* top:12 ⇒ 气泡下沿轻搭在角色头顶（尾巴指向头），不再整块压住角色 */
.page-ai-chat__think-bubble {
  position: absolute;
  top: 19px;
  z-index: 3;
  transform: translateX(-50%);   /* ★ left 给的是气泡**中心**（与角色中心同一坐标系） */
  background-color: #fffdf7;
  border: 3px solid var(--cc-primary-deep);
  border-radius: 16px;
  padding: 3px 12px 5px;
  box-shadow: 0 3px 0 rgba(31, 122, 107, 0.22);
  transition-property: left, top;
  transition-timing-function: linear;
  pointer-events: none;
  /* ★ 不换行：被压窄会竖排成一条（用户「太高了」）⇒ 给足最小宽度并 nowrap */
  white-space: nowrap;
  max-width: none;
  min-width: 92px;
  max-width: min(62vw, 240px);
}

/* 尾巴在气泡下缘、**朝角色那一侧**（CSS 变量由 JS 决定左右） */
.page-ai-chat__think-tail {
  position: absolute;
  bottom: -9px;
  width: 13px;
  height: 13px;
  background-color: #fffdf7;
  border-right: 3px solid var(--cc-primary-deep);
  border-bottom: 3px solid var(--cc-primary-deep);
  border-bottom-right-radius: 4px;
  transform: rotate(45deg);
}

.page-ai-chat__think-tail--left {
  left: 16px;
}

.page-ai-chat__think-tail--right {
  right: 16px;
}

/* ── 音色选择面板（长按喇叭打开）───────────────────────────── */
.page-ai-chat__voice-mask {
  position: fixed;
  left: 0;
  right: 0;
  top: 0;
  bottom: 0;
  z-index: 30;
  background-color: rgba(0, 0, 0, 0.35);
  display: flex;
  align-items: flex-end;
  justify-content: center;
}

.page-ai-chat__voice-panel {
  width: 100%;
  max-width: 520px;
  box-sizing: border-box;
  padding: var(--cc-s-3);
  border-top-left-radius: 20px;
  border-top-right-radius: 20px;
  background-color: #fffdf7;
  padding-bottom: calc(var(--cc-s-3) + env(safe-area-inset-bottom));
}

.page-ai-chat__voice-title {
  display: block;
  font-size: var(--cc-fs-lead);
  font-weight: 600;
  color: var(--cc-text);
}

.page-ai-chat__voice-hint {
  display: block;
  margin-top: 2px;
  font-size: var(--cc-fs-sm);
  color: var(--cc-text-muted);
}

.page-ai-chat__voice-list {
  max-height: 46vh;
  margin-top: var(--cc-s-2);
}

.page-ai-chat__voice-item {
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: space-between;
  min-height: var(--cc-tap-md);
  padding: var(--cc-s-2);
  border-bottom: 1px solid rgba(31, 122, 107, 0.14);
}

.page-ai-chat__voice-item--on {
  background-color: var(--cc-primary-soft);
}

.page-ai-chat__voice-name {
  font-size: var(--cc-fs-body);
  color: var(--cc-text);
}

.page-ai-chat__voice-lang {
  font-size: var(--cc-fs-sm);
  color: var(--cc-text-muted);
}

.page-ai-chat__voice-empty {
  display: block;
  padding: var(--cc-s-3) 0;
  font-size: var(--cc-fs-body);
  color: var(--cc-text-muted);
  text-align: center;
}

.page-ai-chat__voice-close {
  margin-top: var(--cc-s-2);
  min-height: var(--cc-tap-md);
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: var(--cc-r-md);
  background-color: var(--cc-primary);
  color: #fff;
  font-size: var(--cc-fs-body);
}

.page-ai-chat__speaker {
  display: flex;
  flex: 0 0 var(--cc-tap-md);
  align-items: center;
  justify-content: center;
  width: var(--cc-tap-md);
  height: var(--cc-tap-md);
  border-radius: 50%;
  background-color: var(--cc-primary-soft);
  font-size: var(--cc-fs-lead);
  line-height: 1;
  position: relative;   /* ★ 同 ×：必须压过背景层（z 由 hero 内顺序决定） */
  z-index: 2;
}

.page-ai-chat__speaker--off {
  opacity: 0.55;
}



/* ── 思考状态：几套动画轮换（减少等待枯燥）── */
.page-ai-chat__thinking {
  display: flex;
  align-items: center;
  gap: 6px;
}

.page-ai-chat__thinking-text {
  font-size: var(--cc-fs-body);
  color: var(--cc-text-muted);
  white-space: nowrap;      /* ★ 不许换行：换行会让气泡高出一截（用户「太高了」） */
}

.page-ai-chat__thinking::after {
  content: '';
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background-color: var(--cc-primary);
}

.page-ai-chat__thinking--dots::after {
  animation: cc-thinking-bounce 1s infinite ease-in-out;
}

.page-ai-chat__thinking--wave::after {
  animation: cc-thinking-pulse 0.8s infinite ease-in-out;
}

.page-ai-chat__thinking--paws::after {
  border-radius: 40% 60% 55% 45%;
  animation: cc-thinking-wiggle 1.1s infinite ease-in-out;
}

@keyframes cc-thinking-bounce {
  0%, 100% { transform: translateY(0); opacity: 0.5; }
  50% { transform: translateY(-4px); opacity: 1; }
}

@keyframes cc-thinking-pulse {
  0%, 100% { transform: scale(0.8); opacity: 0.4; }
  50% { transform: scale(1.4); opacity: 1; }
}

@keyframes cc-thinking-wiggle {
  0%, 100% { transform: rotate(0deg) scale(1); }
  50% { transform: rotate(25deg) scale(1.15); }
}

.page-ai-chat__row {
  display: flex;
  align-items: flex-start;
  gap: var(--cc-s-2);
  margin-bottom: var(--cc-s-3);
}

.page-ai-chat__row--me {
  justify-content: flex-end;
}

.page-ai-chat__avatar {
  display: flex;
  flex: 0 0 40px;
  width: 40px;
  height: 40px;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background-color: var(--cc-sky-1);
  overflow: hidden;
}

.page-ai-chat__avatar-img {
  width: 100%;
  height: 100%;
}

.page-ai-chat__bubble {
  max-width: calc(100% - 56px);
  min-width: 0;
  padding: var(--cc-s-2) var(--cc-s-3);
  border-radius: var(--cc-r-md);
  background-color: var(--cc-surface);
  border: 1px solid var(--cc-line);
  box-shadow: var(--cc-shadow-card);
}

.page-ai-chat__bubble--text {
  background-color: var(--cc-primary-soft);
  border-color: var(--cc-primary-line);
  border-bottom-right-radius: var(--cc-r-sm);
}

.page-ai-chat__bubble--ai,
.page-ai-chat__bubble--draft,
.page-ai-chat__bubble--degraded,
.page-ai-chat__bubble--risk {
  border-top-left-radius: var(--cc-r-sm);
}

.page-ai-chat__bubble--photo {
  padding: var(--cc-s-2);
}

.page-ai-chat__text {
  display: block;
  font-size: var(--cc-fs-body);
  line-height: var(--cc-lh-base);
  color: var(--cc-text);
  word-break: break-word;
}

.page-ai-chat__bubble--text .page-ai-chat__text {
  color: var(--cc-primary-deep);
  font-weight: 600;
}

.page-ai-chat__photo {
  display: block;
  width: 100%;
}

.page-ai-chat__photo-img {
  display: block;
  width: 100%;
  max-width: 180px;
  height: 110px;
  border-radius: var(--cc-r-sm);
}

.page-ai-chat__photo-label {
  display: block;
  margin-top: var(--cc-s-1);
  font-size: var(--cc-fs-note);
  color: var(--cc-text-2);
}

.page-ai-chat__degraded .page-ai-chat__text {
  color: var(--cc-text-2);
  font-size: var(--cc-fs-sub);
}

.page-ai-chat__risk .page-ai-chat__text {
  color: var(--cc-danger-ink);
  font-weight: 700;
}

/* ── 草案卡：本页唯一的“重音” ─────────────────── */
.page-ai-chat__draft-card {
  margin-top: var(--cc-s-2);
  padding: var(--cc-s-3);
  border: 1px solid var(--cc-line-border);
  border-radius: var(--cc-r-md);
  background-color: var(--cc-surface);
}

.page-ai-chat__draft-head {
  display: flex;
  align-items: center;
  gap: var(--cc-s-2);
  margin-bottom: var(--cc-s-2);
}

.page-ai-chat__draft-pill {
  padding: 2px var(--cc-s-2);
  border-radius: var(--cc-r-pill);
  background-color: var(--cc-accent-soft);
  color: var(--cc-accent-deep);
  font-size: var(--cc-fs-badge);
  font-weight: 700;
}

.page-ai-chat__draft-note {
  font-size: var(--cc-fs-note);
  color: var(--cc-text-2);
}

.page-ai-chat__draft-summary {
  display: block;
  font-size: var(--cc-fs-lead);
  font-weight: 700;
  line-height: var(--cc-lh-tight);
  color: var(--cc-text);
  word-break: break-word;
}

.page-ai-chat__draft-risk {
  display: block;
  margin-top: var(--cc-s-2);
  padding: var(--cc-s-2);
  border-radius: var(--cc-r-sm);
  background-color: var(--cc-danger-soft);
  color: var(--cc-danger-ink);
  font-size: var(--cc-fs-note);
  font-weight: 700;
}

/* 确认失败/缺成员的原因（与风险行同色系，保证对比度达标） */
.page-ai-chat__draft-error {
  display: block;
  margin-top: var(--cc-s-2);
  padding: var(--cc-s-2);
  border-radius: var(--cc-r-sm);
  background-color: var(--cc-danger-soft);
  color: var(--cc-danger-ink);
  font-size: var(--cc-fs-note);
  font-weight: 700;
  line-height: 1.5;
}

/* ── 成员 chip 直选（草案卡内）─────────────────────────────
   可点元素用 view（不用 <text>：内联 span 不带 scoped 的 data-v → 样式选不中 → 盒子 15px） */
.page-ai-chat__draft-members {
  display: block;
  margin-top: var(--cc-s-2);
}

.page-ai-chat__draft-members-label {
  display: block;
  font-size: var(--cc-fs-note);
  color: var(--cc-text-2);
  margin-bottom: var(--cc-s-1);
}

.page-ai-chat__draft-members-row {
  display: flex;
  flex-wrap: wrap;
  gap: var(--cc-s-2);
}

.page-ai-chat__chip {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;              /* 命中区 ≥44px（a11y 门禁） */
  padding: 0 var(--cc-s-3);
  border: 1px solid var(--cc-line);
  border-radius: 999px;
  background-color: var(--cc-surface);
  color: var(--cc-text);
  font-size: var(--cc-fs-body);
  cursor: pointer;
}

.page-ai-chat__chip--on {
  border-color: var(--cc-accent-deep);
  background-color: var(--cc-accent-soft);
  color: var(--cc-accent-deep);   /* 浅底 ≥4.5:1 */
  font-weight: 700;
}

.page-ai-chat__draft-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--cc-s-2);
  margin-top: var(--cc-s-3);
}

.page-ai-chat__draft-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  min-width: 76px;
  min-height: var(--cc-tap-md);
  padding: 0 var(--cc-s-3);
  border-radius: var(--cc-r-sm);
  font-size: var(--cc-fs-body);
  font-weight: 700;
}

.page-ai-chat__draft-btn--ghost {
  border: 1px solid var(--cc-line-border);
  color: var(--cc-text-2);
}

/* 主操作一眼可辨：实心主色；红档换成危险色 */
.page-ai-chat__draft-btn--main {
  background-color: var(--cc-primary);
  color: var(--cc-surface);
}

.page-ai-chat__draft-btn--danger {
  background-color: var(--cc-danger);
}

.page-ai-chat__done {
  align-self: center;
  font-size: var(--cc-fs-note);
  font-weight: 700;
  color: var(--cc-primary-deep);
}

/* ── 底部三模态 ───────────────────────────────── */
.page-ai-chat__composer {
  flex: 0 0 auto;
  position: sticky;
  bottom: 0;
  width: 100%;
  box-sizing: border-box;
  padding: var(--cc-s-2) var(--cc-s-3) calc(var(--cc-s-2) + env(safe-area-inset-bottom));
  border-top: 1px solid var(--cc-line);
  background-color: var(--cc-bg);
}

.page-ai-chat__tools {
  display: flex;
  align-items: center;
  gap: var(--cc-s-2);
  margin-bottom: var(--cc-s-2);
}

.page-ai-chat__tool {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  min-width: var(--cc-tap-md);
  min-height: var(--cc-tap-md);
  height: var(--cc-tap-md);
  padding: 0 var(--cc-s-2);
  border-radius: var(--cc-r-sm);
  background-color: var(--cc-surface);
  border: 1px solid var(--cc-line-border);
  color: var(--cc-primary-deep);
  font-size: var(--cc-fs-note);
  font-weight: 600;
  white-space: nowrap;
}

.page-ai-chat__entry {
  display: flex;
  align-items: center;
  gap: var(--cc-s-2);
  width: 100%;
}

.page-ai-chat__input {
  flex: 1 1 auto;
  min-width: 0;
  height: var(--cc-tap-md);
  padding: 0 var(--cc-s-3);
  border-radius: var(--cc-r-sm);
  background-color: var(--cc-surface);
  color: var(--cc-text);
  font-size: var(--cc-fs-body);
}

.page-ai-chat__placeholder {
  color: var(--cc-text-2);
}

.page-ai-chat__send {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  min-width: var(--cc-tap-md);
  min-height: var(--cc-tap-md);
  padding: 0 var(--cc-s-3);
  border-radius: var(--cc-r-sm);
  background-color: var(--cc-primary);
  color: var(--cc-surface);
  font-size: var(--cc-fs-body);
  font-weight: 700;
  white-space: nowrap;
}

.page-ai-chat__status {
  display: block;
  min-height: var(--cc-s-4);
  margin-top: var(--cc-s-1);
  font-size: var(--cc-fs-note);
  color: var(--cc-text-2);
}

/* ── 我的棉棉：折叠头 44px 命中区，内容只在展开时占用高度 ── */
.page-ai-chat__care {
  margin: var(--cc-s-2) var(--cc-s-3) 0;
  border: 1px solid var(--cc-line);
  border-radius: var(--cc-r-md);
  background-color: var(--cc-surface);
  overflow: hidden;
}

.page-ai-chat__care-head {
  display: flex;
  align-items: center;
  gap: var(--cc-s-2);
  min-height: var(--cc-tap-md);
  padding: 0 var(--cc-s-3);
}

/* 箭头用伪元素：不进可访问名，也不产生 24px 以下的可点子元素 */
.page-ai-chat__care-head::after {
  content: '⌄';
  flex: 0 0 auto;
  font-size: var(--cc-fs-lead);
  font-weight: 700;
  color: var(--cc-primary-deep);
}

.page-ai-chat__care-head[aria-expanded='true']::after {
  content: '⌃';
}

.page-ai-chat__care-title {
  flex: 0 0 auto;
  font-size: var(--cc-fs-body);
  color: var(--cc-text);
}

.page-ai-chat__care-summary {
  flex: 1 1 auto;
  min-width: 0;
  font-size: var(--cc-fs-note);
  color: var(--cc-text-2);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.page-ai-chat__care-body {
  padding: var(--cc-s-3);
  border-top: 1px solid var(--cc-line);
}

.page-ai-chat__care-pet {
  display: flex;
  align-items: center;
  gap: var(--cc-s-3);
}

/* 60px 大号棉棉：只动 transform，尊重减弱动效 */
.page-ai-chat__care-tap {
  display: flex;
  flex: 0 0 60px;
  align-items: center;
  justify-content: center;
  width: 60px;
  height: 60px;
  border-radius: 50%;
  background-color: var(--cc-sky-1);
  will-change: transform;
}

.page-ai-chat__care-tap--hop {
  animation: cc-care-hop 520ms var(--cc-ease) both;
}

@keyframes cc-care-hop {
  0% { transform: translateY(0) scale(1); }
  40% { transform: translateY(-7px) scale(1.06); }
  100% { transform: translateY(0) scale(1); }
}

.page-ai-chat__care-img {
  display: block;
  width: 100%;
  height: 100%;
}

.page-ai-chat__care-info {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.page-ai-chat__care-stage {
  font-size: var(--cc-fs-body);
  font-weight: 700;
  color: var(--cc-text);
}

/* ── S1 成长进度条：圆角槽 + 主色填充；满级换成金边高亮（形状+颜色双编码） ── */
.page-ai-chat__care-growth {
  width: 100%;
  height: 8px;
  border-radius: var(--cc-r-pill);
  background-color: var(--cc-neutral-2);
  overflow: hidden;
}

.page-ai-chat__care-growth-fill {
  height: 100%;
  border-radius: var(--cc-r-pill);
  background-color: var(--cc-primary);
  transition: width 320ms var(--cc-ease);
}

.page-ai-chat__care-growth--max {
  border: 1px solid var(--cc-primary);
  background-color: var(--cc-primary-soft);
}

.page-ai-chat__care-growth-text {
  font-size: var(--cc-fs-note);
  font-weight: 700;
  color: var(--cc-primary-deep);
}

.page-ai-chat__care-today {
  font-size: var(--cc-fs-note);
  color: var(--cc-text-2);
}

.page-ai-chat__care-count {
  font-size: var(--cc-fs-sub);
  font-weight: 700;
  color: var(--cc-primary-deep);
}

.page-ai-chat__care-hint {
  min-height: var(--cc-s-4);
  font-size: var(--cc-fs-note);
  color: var(--cc-text-2);
  word-break: break-word;
}

/* ★ S2：长按抚摸从 aria-label 变成可见文字（复用 u-note） */
.page-ai-chat__care-tip {
  margin-top: 2px;
}

.page-ai-chat__care-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--cc-s-2);
  margin-top: var(--cc-s-3);
}

.page-ai-chat__care-feed {
  display: flex;
  align-items: center;
  justify-content: center;
  min-width: 132px;
  min-height: var(--cc-tap-md);
  padding: 0 var(--cc-s-3);
  border-radius: var(--cc-r-sm);
  background-color: var(--cc-primary);
  color: var(--cc-surface);
  font-size: var(--cc-fs-body);
  font-weight: 700;
}

.page-ai-chat__care-feed--off {
  background-color: var(--cc-neutral-2);
  color: var(--cc-text-disabled);
}

.page-ai-chat__care-no {
  font-size: var(--cc-fs-note);
  color: var(--cc-text-2);
}

/* ── ★ S4 虚弱态常驻提示：跟 care-hint 同字号，但用警示色（温和、不吓唬） ── */
.page-ai-chat__care-weak {
  font-size: var(--cc-fs-note);
  font-weight: 600;
  color: var(--cc-warn, #b4632a);
  word-break: break-word;
}

/* ── ★ S4 多只切换：并排小头像，点谁切谁（单只时整条不渲染） ── */
.page-ai-chat__pets {
  display: flex;
  flex-wrap: wrap;
  gap: var(--cc-s-2);
  margin-bottom: var(--cc-s-3);
}

.page-ai-chat__pet-chip {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  min-width: 56px;
  padding: var(--cc-s-1) var(--cc-s-2);
  border: 1px solid var(--cc-line);
  border-radius: var(--cc-r-sm);
  cursor: pointer;
}

.page-ai-chat__pet-chip--on {
  border-color: var(--cc-primary);
  background-color: var(--cc-primary-soft);
}

.page-ai-chat__pet-chip-img {
  width: 40px;
  height: 40px;
}

.page-ai-chat__pet-chip-name {
  max-width: 72px;
  font-size: var(--cc-fs-badge);
  color: var(--cc-text-2);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.page-ai-chat__pet-chip:focus-visible {
  outline: 2px solid var(--cc-primary);
  outline-offset: 2px;
}

.page-ai-chat__care-head:focus-visible,
.page-ai-chat__care-tap:focus-visible,
.page-ai-chat__care-feed:focus-visible,
.page-ai-chat__pet-chip:focus-visible {
  outline: 2px solid var(--cc-primary);
  outline-offset: 2px;
}

/* ── ★ S3 棉铃商店：养成面板内展开（不新开页面），样式全部走 tokens ── */
.page-ai-chat__shop {
  margin-top: var(--cc-s-3);
}

.page-ai-chat__shop-toggle {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: var(--cc-tap-md);          /* 触控命中区 ≥44px */
  padding: 0 var(--cc-s-3);
  border-radius: var(--cc-r-sm);
  background-color: var(--cc-primary-soft);
  color: var(--cc-primary-deep);
  font-size: var(--cc-fs-body);
  font-weight: 700;
}

.page-ai-chat__shop-balance {
  font-size: var(--cc-fs-note);
  font-weight: 700;
}

.page-ai-chat__shop-list {
  display: flex;
  flex-direction: column;
  margin-top: var(--cc-s-2);
}

/* ★ S5 节日横幅：商店顶部一行「🎄 圣诞限定上架中（还剩 N 天）」 */
.page-ai-chat__shop-season {
  padding: var(--cc-s-2) var(--cc-s-3);
  border-radius: var(--cc-r-sm);
  background: var(--cc-neutral);
  font-size: var(--cc-fs-note);
  color: var(--cc-text);
}

.page-ai-chat__shop-item {
  display: flex;
  align-items: center;
  gap: var(--cc-s-2);
  padding: var(--cc-s-2) 0;
  border-bottom: 1px solid var(--cc-line);
}

.page-ai-chat__shop-info {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  min-width: 0;                          /* 长描述不撑破行 */
}

.page-ai-chat__shop-name {
  font-size: var(--cc-fs-body);
  font-weight: 700;
  color: var(--cc-text);
}

/* ★ S5 节日商品徽标（emoji）+ 稀有度标签同行展示 */
.page-ai-chat__shop-name-row {
  display: flex;
  align-items: center;
  gap: var(--cc-s-1, 4px);
  min-width: 0;
}

.page-ai-chat__shop-flag {
  font-size: var(--cc-fs-note);
  flex: none;
}

.page-ai-chat__shop-meta {
  font-size: var(--cc-fs-note);
  font-weight: 700;
  color: var(--cc-primary-deep);
}

.page-ai-chat__shop-desc {
  font-size: var(--cc-fs-note);
  color: var(--cc-text-2);
  word-break: break-word;
}

.page-ai-chat__shop-note {
  font-size: var(--cc-fs-note);
  color: var(--cc-warn-ink);
}

.page-ai-chat__shop-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 auto;
  min-width: 72px;
  min-height: var(--cc-tap-md);          /* 触控命中区 ≥44px */
  padding: 0 var(--cc-s-2);
  border-radius: var(--cc-r-sm);
  background-color: var(--cc-primary);
  color: var(--cc-surface);
  font-size: var(--cc-fs-body);
  font-weight: 700;
}

.page-ai-chat__shop-btn--off {
  background-color: var(--cc-neutral-2);
  color: var(--cc-text-disabled);
}

.page-ai-chat__shop-btn--worn {
  background-color: var(--cc-neutral-2);
  color: var(--cc-text-2);
}

.page-ai-chat__shop-empty {
  padding: var(--cc-s-2) 0;
  font-size: var(--cc-fs-note);
  color: var(--cc-text-2);
}

.page-ai-chat__shop-toggle:focus-visible,
.page-ai-chat__shop-btn:focus-visible {
  outline: 2px solid var(--cc-primary);
  outline-offset: 2px;
}

/* 头像叠装饰：铺满 care-tap（60px 圆），bg 槽先垫底、配件在上（wornLayers 排好序） */
.page-ai-chat__care-tap {
  position: relative;
}

.page-ai-chat__care-layer {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;                  /* 装饰不吃长按抚摸的手势 */
}

@media (prefers-reduced-motion: reduce) {
  .page-ai-chat__care-tap--hop { animation: none !important; }
  /* 减弱动效：头图大号棉棉两层 + 养成面板的棉棉全部停动，只保留换表情（语义仍可读） */
  .page-ai-chat__hero-layer--bg,
  .page-ai-chat__hero-layer--char,
  .page-ai-chat__care-img { animation: none !important; }
  .page-ai-chat__celebrate { animation: none !important; }
}

/* ── ★ S1 阶段进阶浮层：照搬今天页打卡庆祝浮层的样式与动画（不另起视觉）────── */
.page-ai-chat__celebrate {
  position: fixed;
  left: 50%;
  top: 96px;
  transform: translateX(-50%);
  z-index: 900;
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: var(--cc-s-2);
  padding: var(--cc-s-2) var(--cc-s-3);
  border-radius: var(--cc-r-lg);
  border: 2px solid var(--cc-primary);
  box-shadow: 0 8px 20px rgba(31, 122, 107, 0.22);
  animation: cc-celebrate-in 260ms var(--cc-ease);
}

.page-ai-chat__celebrate-icon {
  font-size: 26px;
  line-height: 1;
}

.page-ai-chat__celebrate-body {
  display: flex;
  flex-direction: column;
}

.page-ai-chat__celebrate-text {
  font-size: var(--cc-fs-body);
  font-weight: 600;
  color: var(--cc-primary-deep);
}

.page-ai-chat__celebrate-sub {
  font-size: var(--cc-fs-note);
  color: var(--cc-text-2);
}

@keyframes cc-celebrate-in {
  0% { transform: translateX(-50%) translateY(14px) scale(0.9); opacity: 0; }
  100% { transform: translateX(-50%) translateY(0) scale(1); opacity: 1; }
}

/* ── §18 PIN 闸门 / 确认卡（写操作前身份 + 黄红档确认）── */
.page-ai-chat__gate {
  position: fixed;
  left: 50%;
  bottom: 88px;
  z-index: 30;
  width: min(360px, calc(100vw - 32px));
  margin-left: min(-180px, calc(-50vw + 16px));
  padding: var(--cc-s-4);
  border-radius: var(--cc-r-lg);
  background-color: var(--cc-surface);
  box-shadow: 0 10px 34px rgba(30, 40, 25, 0.22);
}

.page-ai-chat__gate-title {
  display: block;
  font-size: var(--cc-fs-title);
  font-weight: 700;
  color: var(--cc-text);
}

.page-ai-chat__gate-desc {
  display: block;
  margin: 6px 0 10px;
  font-size: var(--cc-fs-body);
  color: var(--cc-text-muted);
}

.page-ai-chat__gate-input {
  width: 100%;
  min-height: 44px;
  padding: 0 var(--cc-s-3);
  border: 1px solid var(--cc-line);
  border-radius: var(--cc-r-sm);
  background-color: var(--cc-bg);
  color: var(--cc-text);
  font-size: var(--cc-fs-body);
}

.page-ai-chat__gate-members {
  display: flex;
  flex-wrap: wrap;
  gap: var(--cc-s-2);
  margin-bottom: 8px;
}

.page-ai-chat__gate-member {
  min-height: 36px;
  padding: 0 12px;
  display: flex;
  align-items: center;
  border-radius: var(--cc-r-sm);
  background-color: var(--cc-surface-2);
  color: var(--cc-text);
  font-size: var(--cc-fs-body);
}

.page-ai-chat__gate-member--on {
  background-color: var(--cc-primary);
  color: #fff;
}

.page-ai-chat__gate-error {
  display: block;
  margin-top: 6px;
  color: var(--cc-danger-ink);
  font-size: var(--cc-fs-caption);
}

.page-ai-chat__gate-actions {
  display: flex;
  gap: var(--cc-s-2);
  margin-top: 12px;
}

.page-ai-chat__gate-btn {
  flex: 1 1 0;
  min-height: 44px;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: var(--cc-r-sm);
  background-color: var(--cc-surface-2);
  color: var(--cc-text);
  font-size: var(--cc-fs-body);
}

.page-ai-chat__gate-btn--go {
  background-color: var(--cc-primary);
  color: #fff;
}

</style>