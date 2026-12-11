import {
	createSSRApp
} from "vue";
import App from "./App.vue";
import PetMascot from "./components/pet-mascot/pet-mascot.vue";

export function createApp() {
	const app = createSSRApp(App);
	// 全局注册：四个 tab 页的 hero 里只换那一个 <image>，不重复 import / 不重复取建议
	app.component("pet-mascot", PetMascot);
	return {
		app,
	};
}
