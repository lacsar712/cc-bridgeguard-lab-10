const BGHistoryView = {
  props: ["refreshKey"],
  data() {
    return { timeline: null, shift: [], error: '', filter: '' };
  },
  computed: {
    audits() {
      const rows = (this.timeline && this.timeline.audits) || [];
      if (!this.filter) return rows;
      const f = this.filter.toLowerCase();
      return rows.filter(r => JSON.stringify(r).toLowerCase().includes(f));
    },
    changes() {
      const rows = (this.timeline && this.timeline.changes) || [];
      if (!this.filter) return rows;
      const f = this.filter.toLowerCase();
      return rows.filter(r => JSON.stringify(r).toLowerCase().includes(f));
    },
    shiftRows() {
      if (!this.filter) return this.shift;
      const f = this.filter.toLowerCase();
      return this.shift.filter(r => JSON.stringify(r).toLowerCase().includes(f));
    },
  },
  template: `
    <section class="panel bridge-panel">
      <header class="panel-head">
        <h2>沿革审计</h2>
        <p class="hint">跨链桥铸赎守卫 · 对账赎类当班册与沿革</p>
        <input class="filter" v-model="filter" placeholder="筛选关键字…" />
      </header>

      <details class="help-block">
        <summary>守卫台说明 · 沿革审计</summary>
        <p>对账不得把影子赎回计入已入账须写进铸赎当班册；邻题日切放行词拒入册；释册勾稽不复用总览枪。</p>
        <p>只核赎类分栏，禁借双铸邻题话。</p>
        <ul>
          <li>域：其它垂类行业 / web3 跨链桥资产铸赎</li>
          <li>当班册：对账赎类口径与放行词</li>
          <li>空桩：终局性预言机桥、合规筛查桥返回 501</li>
        </ul>
      </details>
      <p v-if="error" class="err">{{ error }}</p>

      <h3>铸赎当班册</h3>
      <ul class="dense" v-if="shiftRows.length">
        <li v-for="s in shiftRows" :key="s.id">{{ s.action }} · {{ s.detail }} <span class="badge">{{ s.actor }}</span></li>
      </ul>
      <p v-else class="hint">暂无当班册条目</p>

      <h3>审计</h3>
      <ul class="dense"><li v-for="a in audits" :key="a.id">{{ a.action }} · {{ a.target }}</li></ul>
      <h3>沿革</h3>
      <ul class="dense"><li v-for="c in changes" :key="c.id">{{ c.entity_type }}#{{ c.entity_id }}</li></ul>
    </section>
  `,
  async mounted() { await this.load(); },
  watch: { refreshKey() { this.load(); } },
  methods: {
    async load() {
      try {
        this.timeline = await BridgeAPI.timeline();
        this.shift = await BridgeAPI.shift_book();
        this.error = '';
      } catch (e) { this.error = e.message; }
    },
  },
};
