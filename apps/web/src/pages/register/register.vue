<template>
  <view class="u-page page-register">
    <!-- 页头：天空渐变 + 步骤胶囊 + 棉棉 -->
    <view class="u-hero page-register__hero">
      <view class="u-hero__text">
        <view class="page-register__steps">
          <view class="page-register__step" :class="{ 'page-register__step--on': step === 1 }">
            <text class="page-register__step-index">1</text>
            <text class="page-register__step-text">账号</text>
          </view>
          <view class="page-register__step-line" :class="{ 'page-register__step-line--on': step === 2 }"></view>
          <view class="page-register__step" :class="{ 'page-register__step--on': step === 2 }">
            <text class="page-register__step-index">2</text>
            <text class="page-register__step-text">家人</text>
          </view>
        </view>
      </view>
      <image class="u-hero__mascot" src="/static/cotton/cotton_mascot_smile.webp" mode="aspectFit"  alt=""/>
    </view>

    <!-- ── 步骤 1：账号 ─────────────────────────── -->
    <view v-if="step === 1" class="u-card">
      <text class="u-note page-register__intro">手机号是家庭账号，一个家注册一次；下一步填家人，生日就是每个家人的 PIN（可改）。</text>
      <view class="u-field">
        <text class="u-field__label">手机号</text>
        <view class="u-field__control">
          <input
            class="u-input"
            type="number"
            maxlength="11"
            placeholder="11 位手机号（登录用）"
            placeholder-class="u-field__value--placeholder"
            :value="form.phone"
            @input="onInput('phone', $event)" aria-label="手机号"/>
        </view>
      </view>
      <view class="u-field">
        <text class="u-field__label">密码</text>
        <view class="u-field__control">
          <input
            class="u-input"
            password
            placeholder="至少 6 位"
            placeholder-class="u-field__value--placeholder"
            :value="form.password"
            @input="onInput('password', $event)" aria-label="密码"/>
        </view>
      </view>
      <view class="u-field">
        <text class="u-field__label">确认密码</text>
        <view class="u-field__control">
          <input
            class="u-input"
            password
            placeholder="再输一次"
            placeholder-class="u-field__value--placeholder"
            :value="form.confirm"
            @input="onInput('confirm', $event)" aria-label="确认密码"/>
        </view>
      </view>
      <view class="u-field">
        <text class="u-field__label">家庭名称</text>
        <view class="u-field__control">
          <input
            class="u-input"
            placeholder="选填，例如「我们家」"
            placeholder-class="u-field__value--placeholder"
            :value="form.familyName"
            @input="onInput('familyName', $event)" aria-label="家庭名称"/>
        </view>
      </view>
      <text class="u-note page-register__hint">一家人一个账号：这个手机号登录后能看到全家的课。</text>
    </view>

    <!-- ── 步骤 2：全家成员（一屏卡片）───────────── -->
    <view v-else class="page-register__members">
      <view class="page-register__members-head">
        <text class="u-sub">把家里上课的人都填上，出生日期就是 TA 的登录 PIN。</text>
      </view>

      <view v-for="(member, index) in members" :key="index" class="u-card page-register__member">
        <view class="page-register__member-head">
          <text class="u-strong">{{ index === 0 ? '我（账号本人）' : '家人 ' + (index + 1) }}</text>
          <text
            v-if="members.length > 1"
            class="page-register__remove"
            @click="removeMember(index)"
          >删除</text>
        </view>

        <!-- 12 动物横滑选择器：默认随机一只，可点选 -->
        <scroll-view class="page-register__animals" scroll-x :show-scrollbar="false">
          <view
            v-for="animal in ANIMALS"
            :key="animal"
            class="page-register__animal"
            :class="{ 'page-register__animal--on': member.avatar === animal }"
            @click="setAvatar(index, animal)"
          >{{ animal }}</view>
        </scroll-view>

        <view class="u-field">
          <text class="u-field__label">姓名</text>
          <view class="u-field__control">
            <input
              class="u-input"
              placeholder="怎么称呼"
              placeholder-class="u-field__value--placeholder"
              :value="member.name"
              @input="onMemberInput(index, 'name', $event)" aria-label="姓名"/>
          </view>
        </view>

        <view class="u-field page-register__field--column">
          <text class="u-field__label">关系</text>
          <view class="page-register__relations">
            <view
              v-for="option in RELATION_OPTIONS"
              :key="option"
              class="u-chip"
              :class="{ 'u-chip--on': member.relation === option }"
              @click="setRelation(index, option)"
            >{{ option }}</view>
          </view>
          <input
            v-if="member.relation === '其他'"
            class="u-input page-register__relation-custom"
            placeholder="填个关系，例如「姑姑」"
            placeholder-class="u-field__value--placeholder"
            :value="member.relationCustom"
            @input="onMemberInput(index, 'relationCustom', $event)" aria-label="关系"/>
        </view>

        <view class="u-field">
          <text class="u-field__label">生日</text>
          <view class="u-field__control">
            <picker
              mode="date"
              :value="member.birthDate"
              :end="todayText"
              class="page-register__picker"
              @change="onBirthChange(index, $event)"
            >
              <view class="u-field__value" :class="{ 'u-field__value--placeholder': !member.birthDate }">
                {{ member.birthDate || '选择出生日期' }}
              </view>
            </picker>
          </view>
        </view>

        <text class="u-note page-register__pin-hint">🔒 TA 的登录 PIN 就是这个生日，可改</text>
      </view>

      <button class="u-btn u-btn--ghost u-btn--block" @click="addMember">＋ 再加一个家人</button>
      <text class="u-note page-register__hint">至少 1 位；第 1 位是账号本人（家长）。</text>
    </view>

    <view v-if="errorText" class="page-register__error">
      <text>{{ errorText }}</text>
    </view>

    <view class="page-register__actions">
      <button
        v-if="step === 2"
        class="u-btn u-btn--ghost u-btn--block page-register__back"
        @click="step = 1"
      >上一步</button>
      <button
        class="u-btn u-btn--primary u-btn--block"
        :class="{ 'u-btn--disabled': loading }"
        :disabled="loading"
        @click="step === 1 ? nextStep() : submit()"
      >
        {{ loading ? '提交中…' : (step === 1 ? '下一步' : '注册并进入') }}
      </button>
    </view>
  </view>
</template>

<script>
import { register } from '../../stores/auth.js'
import { isPassword, isPhone } from '../../utils/validate.js'
import { toast } from '../../utils/notify.js'
import { todayText } from '../../utils/date.js'
import { ANIMAL_AVATARS, randomAnimal } from '../../utils/animals.js'

/** 关系候选（第一个是家长类，其余是同辈 / 晚辈）。 */
const RELATION_OPTIONS = [
  '爸爸', '妈妈', '爷爷', '奶奶', '外公', '外婆',
  '哥哥', '姐姐', '弟弟', '妹妹', '儿子', '女儿', '其他',
]
/** 家长类关系 → role=parent，其余 → student（后端只认这两个值）。 */
const PARENT_RELATIONS = ['爸爸', '妈妈', '爷爷', '奶奶', '外公', '外婆']

function emptyMember(isOwner) {
  return {
    name: '',
    relation: '',
    relationCustom: '',
    birthDate: '',
    avatar: randomAnimal(),
    role: isOwner ? 'parent' : 'student',
    isOwner: !!isOwner,
  }
}

export default {
  data() {
    return {
      RELATION_OPTIONS: RELATION_OPTIONS,
      ANIMALS: ANIMAL_AVATARS,
      todayText: todayText(),
      step: 1,
      form: { phone: '', password: '', confirm: '', familyName: '' },
      members: [emptyMember(true)],
      errorText: '',
      loading: false,
    }
  },
  methods: {
    onInput(key, event) {
      this.form[key] = event.detail.value
    },
    onMemberInput(index, key, event) {
      this.members[index][key] = event.detail.value
    },
    setRelation(index, relation) {
      this.members[index].relation = relation
      if (relation !== '其他') {
        this.members[index].relationCustom = ''
        this.members[index].role = PARENT_RELATIONS.indexOf(relation) >= 0 ? 'parent' : 'student'
      }
    },
    onBirthChange(index, event) {
      this.members[index].birthDate = event.detail.value
    },
    setAvatar(index, animal) {
      this.members[index].avatar = animal
    },
    addMember() {
      this.members.push(emptyMember(false))
    },
    removeMember(index) {
      this.members.splice(index, 1)
    },
    nextStep() {
      this.errorText = ''
      const phone = String(this.form.phone || '').trim()
      const password = String(this.form.password || '')
      if (!isPhone(phone)) {
        this.errorText = '手机号格式不对'
        return
      }
      if (!isPassword(password)) {
        this.errorText = '密码至少 6 位'
        return
      }
      if (password !== String(this.form.confirm || '')) {
        this.errorText = '两次输入的密码不一样'
        return
      }
      this.step = 2
    },
    async submit() {
      if (this.loading) return
      this.errorText = ''
      const members = this.members.map((member, index) => {
        const relation = member.relation === '其他'
          ? String(member.relationCustom || '').trim()
          : member.relation
        return {
          name: String(member.name || '').trim(),
          relation: relation,
          birth_date: member.birthDate,
          avatar: member.avatar,
          role: member.role,
          is_owner: index === 0,
        }
      })
      for (let index = 0; index < members.length; index++) {
        if (!members[index].name) {
          this.errorText = '第 ' + (index + 1) + ' 位成员的名字不能为空'
          return
        }
        if (!members[index].birth_date) {
          this.errorText = '第 ' + (index + 1) + ' 位成员还没选生日（生日就是 TA 的 PIN）'
          return
        }
      }
      const payload = {
        phone: String(this.form.phone || '').trim(),
        password: String(this.form.password || ''),
        family_name: String(this.form.familyName || '').trim(),
        nickname: members[0].name,
        members: members,
      }
      this.loading = true
      try {
        await register(payload)
        toast('注册成功，欢迎加入')
        uni.redirectTo({ url: '/pages/register-success/register-success' })
      } catch (err) {
        // 错误文案原样展示
        this.errorText = err && err.message ? err.message : '注册失败，请重试'
        if (!err || !err.handled) {
          toast(this.errorText)
        }
      } finally {
        this.loading = false
      }
    },
  },
}
</script>

<style scoped>
.page-register__steps {
  display: flex;
  align-items: center;
}

/* 步骤指示胶囊化（§114）：未选灰米，选中粉底 + 棉花粉描边 */
.page-register__step {
  display: inline-flex;
  align-items: center;
  padding: 4px 10px 4px 5px;
  border-radius: 499.5px;
  background-color: var(--cc-neutral);
  border: 1px solid transparent;
  color: var(--cc-text-2);
  font-size: 15px;
}

.page-register__step--on {
  background-color: var(--cc-sky-1);
  border-color: var(--cc-sky-line);
  color: var(--cc-sky-ink);
  font-weight: 700;
}

.page-register__step-index {
  width: 22px;
  height: 22px;
  line-height: 22px;
  text-align: center;
  border-radius: 50%;
  background-color: var(--cc-neutral-3);
  color: var(--cc-text-2);
  font-size: 14px;
  margin-right: 5px;
}

.page-register__step--on .page-register__step-index {
  background-color: var(--cc-sky-ink);
  color: var(--cc-surface);
}

.page-register__step-text {
  font-size: 15px;
}

.page-register__step-line {
  flex: 1;
  min-width: 12px;
  height: 1px;
  background-color: var(--cc-neutral-3);
  margin: 0 6px;
}

.page-register__step-line--on {
  background-color: var(--cc-sky-line);
}

.page-register__hint {
  display: block;
  margin-top: 8px;
}

.page-register__members-head {
  margin-bottom: 10px;
}

.page-register__member {
  padding-top: 10px;
}

.page-register__animals {
  width: 100%;
  white-space: nowrap;
  margin-bottom: 6px;
}

.page-register__animal {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 48px;
  height: 48px;
  margin-right: 8px;
  border-radius: 50%;
  border: 1px solid transparent;
  background-color: var(--cc-neutral);
  font-size: 26px;
  line-height: 1;
}

.page-register__animal--on {
  background-color: var(--cc-primary-soft);
  border-color: var(--cc-primary);
}

.page-register__member-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}

.page-register__remove {
  font-size: 15px;
  color: var(--cc-danger);
  padding: 4px 6px;
}

.page-register__field--column {
  display: block;
  padding: 8px 0;
}

.page-register__field--column .u-field__label {
  display: block;
  margin-bottom: 6px;
}

.page-register__relations {
  display: flex;
  flex-wrap: wrap;
}

.page-register__relation-custom {
  margin-top: 4px;
}

.page-register__picker {
  width: 100%;
}

.page-register__pin-hint {
  display: block;
  margin-top: 6px;
  color: var(--cc-primary-deep);
}

.page-register__error {
  margin-top: 4px;
  padding: 8px 10px;
  border-radius: 6px;
  background-color: var(--cc-danger-soft);
  color: var(--cc-danger-ink);
  font-size: 15px;
}

.page-register__actions {
  margin-top: 12px;
}

.page-register__back {
  margin-bottom: 10px;
}

.page-register__intro {
  display: block;
  margin-bottom: 10px;
  padding: 8px 10px;
  background-color: var(--cc-warn-soft);
  border-radius: 8px;
  line-height: 1.6;
}
</style>
