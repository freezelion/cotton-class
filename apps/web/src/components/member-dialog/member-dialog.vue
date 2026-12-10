<template>
  <view class="u-sheet__mask" @click="close"></view>
  <view class="u-sheet__panel cc-member">
    <view class="u-sheet__head">
      <text class="u-strong">{{ member ? '编辑成员' : '新增成员' }}</text>
      <text class="u-note">出生日期就是 TA 的登录 PIN（可改）</text>
    </view>

    <view class="u-sheet__body">
      <view class="u-field">
        <text class="u-field__label">姓名</text>
        <view class="u-field__control">
          <input
            class="u-input"
            placeholder="怎么称呼"
            placeholder-class="u-field__value--placeholder"
            :value="form.name"
            @input="onInput('name', $event)" aria-label="姓名"/>
        </view>
      </view>

      <view class="u-field cc-member__column">
        <text class="u-field__label">头像</text>
        <avatar-picker
          :value="form.avatar"
          :name="form.name"
          @change="onAvatarChange"
        />
      </view>

      <view class="u-field cc-member__column">
        <text class="u-field__label">关系</text>
        <view class="cc-member__relations">
          <view
            v-for="option in RELATION_OPTIONS"
            :key="option"
            class="u-chip"
            :class="{ 'u-chip--on': form.relation === option }"
            @click="setRelation(option)"
          >{{ option }}</view>
        </view>
        <input
          v-if="form.relation === '其他'"
          class="u-input cc-member__custom"
          placeholder="填个关系，例如「姑姑」"
          placeholder-class="u-field__value--placeholder"
          :value="form.relationCustom"
          @input="onInput('relationCustom', $event)" aria-label="关系"/>
      </view>

      <view class="u-field">
        <text class="u-field__label">生日</text>
        <view class="u-field__control">
          <picker
            mode="date"
            :value="form.birthDate"
            :end="todayText"
            class="cc-member__picker"
            @change="onBirthChange"
          >
            <view class="u-field__value" :class="{ 'u-field__value--placeholder': !form.birthDate }">
              {{ form.birthDate || '选择出生日期' }}
            </view>
          </picker>
        </view>
      </view>

      <text class="u-note cc-member__hint">🔒 TA 的登录 PIN 就是这个生日，可改</text>
      <text v-if="errorText" class="cc-member__error">{{ errorText }}</text>
    </view>

    <view class="u-sheet__foot">
      <view class="cc-member__actions">
        <button class="u-btn u-btn--ghost u-col" @click="close">取消</button>
        <button
          class="u-btn u-btn--primary u-col cc-member__ok"
          :class="{ 'u-btn--disabled': submitting }"
          :disabled="submitting"
          @click="submit"
        >{{ submitting ? '保存中…' : '保存' }}</button>
      </view>
    </view>
  </view>
</template>

<script>
import { todayText } from '../../utils/date.js'

const RELATION_OPTIONS = [
  '爸爸', '妈妈', '爷爷', '奶奶', '外公', '外婆',
  '哥哥', '姐姐', '弟弟', '妹妹', '儿子', '女儿', '其他',
]
const PARENT_RELATIONS = ['爸爸', '妈妈', '爷爷', '奶奶', '外公', '外婆']

export default {
  props: {
    /** 传 null = 新增；传成员对象 = 编辑（回填）。 */
    member: { type: Object, default: null },
  },
  emits: ['close', 'submit'],
  data() {
    return {
      RELATION_OPTIONS: RELATION_OPTIONS,
      todayText: todayText(),
      submitting: false,
      errorText: '',
      form: {
        name: '',
        relation: '',
        relationCustom: '',
        birthDate: '',
        role: 'student',
        avatar: '',
      },
    }
  },
  watch: {
    member: {
      immediate: true,
      handler(value) {
        this.reset(value)
      },
    },
  },
  methods: {
    reset(member) {
      this.errorText = ''
      if (!member) {
        this.form = { name: '', relation: '', relationCustom: '', birthDate: '', role: 'student', avatar: '' }
        return
      }
      const relation = member.relation || ''
      const isCustom = relation && RELATION_OPTIONS.indexOf(relation) < 0
      this.form = {
        name: member.name || '',
        relation: isCustom ? '其他' : relation,
        relationCustom: isCustom ? relation : '',
        birthDate: member.birth_date || '',
        role: member.role || 'student',
        // 编辑时回显当前头像；未设过则留空（回落首字）
        avatar: member.avatar || '',
      }
    },
    onInput(key, event) {
      this.form[key] = event.detail.value
    },
    setRelation(relation) {
      this.form.relation = relation
      if (relation !== '其他') {
        this.form.relationCustom = ''
        this.form.role = PARENT_RELATIONS.indexOf(relation) >= 0 ? 'parent' : 'student'
      }
    },
    onBirthChange(event) {
      this.form.birthDate = event.detail.value
    },
    onAvatarChange(emoji) {
      this.form.avatar = emoji
    },
    close() {
      this.$emit('close')
    },
    submit() {
      this.errorText = ''
      const name = String(this.form.name || '').trim()
      if (!name) {
        this.errorText = '名字不能为空'
        return
      }
      if (!this.form.birthDate) {
        this.errorText = '生日不能为空（生日就是 TA 的 PIN）'
        return
      }
      this.submitting = true
      this.$emit('submit', {
        id: this.member ? this.member.id : '',
        name: name,
        relation: this.form.relation === '其他'
          ? String(this.form.relationCustom || '').trim()
          : this.form.relation,
        birth_date: this.form.birthDate,
        role: this.form.role,
        is_owner: this.member ? !!this.member.is_owner : false,
        // 头像以选择器当前值为准；未选传 null，后端回落首字头像
        avatar: this.form.avatar || null,
      })
    },
  },
}
</script>

<style scoped>
.cc-member__column {
  display: block;
  padding: 8px 0;
}

.cc-member__column .u-field__label {
  display: block;
  margin-bottom: 6px;
}

.cc-member__relations {
  display: flex;
  flex-wrap: wrap;
}

.cc-member__custom {
  margin-top: 4px;
}

.cc-member__picker {
  width: 100%;
}

.cc-member__hint {
  display: block;
  margin-top: 6px;
  color: var(--cc-primary-deep);
}

.cc-member__error {
  display: block;
  margin-top: 8px;
  color: var(--cc-danger);
  font-size: 15px;
}

.cc-member__actions {
  display: flex;
}

.cc-member__actions .u-btn {
  margin: 0 4px;
}

.cc-member__ok {
  margin-left: 8px !important;
}
</style>
