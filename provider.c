/* Bread DECtalk provider. Upstream engine notices are in UPSTREAM-NOTICES.txt. */
#define _POSIX_C_SOURCE 200809L
#include "epsonapi.h"
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define INPUT_LIMIT 65536u
#define AUDIO_LIMIT (16u * 1024u * 1024u)
struct person { const char *id, *name, *native; };
static const struct person people[] = {
    {"paul","Paul","np"}, {"betty","Betty","nb"}, {"harry","Harry","nh"},
    {"frank","Frank","nf"}, {"dennis","Dennis","nd"}, {"kit","Kit","nk"},
    {"ursula","Ursula","nu"}, {"rita","Rita","nr"}, {"wendy","Wendy","nw"}
};
static unsigned char *audio;
static size_t audio_size, audio_capacity;
static int audio_failed;

static short *receive_audio(short *samples, long count, int phoneme) {
    (void)phoneme;
    if (audio_failed) return samples;
    if (count < 0 || (size_t)count > (AUDIO_LIMIT-audio_size)/2) {
        audio_failed=1; TextToSpeechReset(); return samples;
    }
    size_t bytes=(size_t)count*2, needed=audio_size+bytes;
    if (needed>audio_capacity) {
        size_t capacity=audio_capacity ? audio_capacity : 4096;
        while (capacity<needed) capacity*=2;
        unsigned char *next=realloc(audio,capacity);
        if (!next) {audio_failed=1;TextToSpeechReset();return samples;}
        audio=next;audio_capacity=capacity;
    }
    /* Engine samples are signed 16-bit. Emit PCM little endian on every host. */
    for (long i=0;i<count;++i) {
        unsigned value=(uint16_t)samples[i];
        audio[audio_size++]=(unsigned char)value;
        audio[audio_size++]=(unsigned char)(value>>8);
    }
    return samples;
}

/* DECtalk's English engine consumes its legacy single-byte character set.
 * Decode UTF-8 ourselves: no runtime locale, iconv modules or dictionary files.
 * Preserve Latin-1/Windows punctuation, replace other scripts by spaces.
 * Plain text brackets cannot introduce DECtalk command/phoneme instructions. */
static int convert_utf8(const unsigned char *in,size_t length,char *out) {
    static const uint16_t cp1252[32]={
        0x20ac,0,0x201a,0x0192,0x201e,0x2026,0x2020,0x2021,
        0x02c6,0x2030,0x0160,0x2039,0x0152,0,0x017d,0,
        0,0x2018,0x2019,0x201c,0x201d,0x2022,0x2013,0x2014,
        0x02dc,0x2122,0x0161,0x203a,0x0153,0,0x017e,0x0178};
    size_t n=0;
    for(size_t i=0;i<length;) {
        uint32_t c=in[i++], minimum=0;unsigned more=0;
        if(c>=0xc2&&c<=0xdf){c&=31;more=1;minimum=0x80;}
        else if(c>=0xe0&&c<=0xef){c&=15;more=2;minimum=0x800;}
        else if(c>=0xf0&&c<=0xf4){c&=7;more=3;minimum=0x10000;}
        else if(c>=0x80)return 0;
        if(more>length-i)return 0;
        for(unsigned j=0;j<more;++j){unsigned b=in[i++];if((b&0xc0)!=0x80)return 0;c=(c<<6)|(b&63);}
        if(c<minimum||c>0x10ffff||(c>=0xd800&&c<=0xdfff)||c==0)return 0;
        unsigned byte=' ';
        if(c<128)byte=c;
        else if(c>=0xa0&&c<=0xff)byte=c;
        else for(unsigned j=0;j<32;++j)if(c==cp1252[j]){byte=0x80+j;break;}
        if(byte=='[')byte='(';else if(byte==']')byte=')';
        if(byte<32&&byte!='\n'&&byte!='\r'&&byte!='\t')byte=' ';
        out[n++]=(char)byte;
    }
    out[n]=0;return 1;
}
static void le32(unsigned char *p,uint32_t v) {
    p[0]=(unsigned char)v;p[1]=(unsigned char)(v>>8);p[2]=(unsigned char)(v>>16);p[3]=(unsigned char)(v>>24);
}
static int fail(const char *message) {fprintf(stderr,"DECtalk: %s\n",message);return 1;}
int main(int argc,char **argv) {
    if(argc==2&&!strcmp(argv[1],"voices")) {
        for(size_t i=0;i<sizeof people/sizeof people[0];++i)
            if(printf("%s\t%s\n",people[i].id,people[i].name)<0)return 1;
        return fflush(stdout)!=0;
    }
    if(argc!=4||strcmp(argv[1],"synthesize"))return fail("usage: provider voices | synthesize VOICE RATE");
    const struct person *voice=NULL;
    for(size_t i=0;i<sizeof people/sizeof people[0];++i)if(!strcmp(argv[2],people[i].id))voice=&people[i];
    if(!voice)return fail("unknown voice");
    int rate=0;
    if(!argv[3][0]||strlen(argv[3])>3)return fail("invalid rate");
    for(const char *p=argv[3];*p;++p){if(*p<'0'||*p>'9')return fail("invalid rate");rate=rate*10+*p-'0';}
    if(rate<80||rate>450)return fail("rate must be 80 through 450");
    unsigned char *input=malloc(INPUT_LIMIT+1);char *text=malloc(INPUT_LIMIT+1);
    if(!input||!text){free(input);free(text);return fail("out of memory");}
    size_t length=fread(input,1,INPUT_LIMIT+1,stdin);
    if(ferror(stdin)||length>INPUT_LIMIT){free(input);free(text);return fail("input exceeds 64 KiB or could not be read");}
    if(!convert_utf8(input,length,text)){free(input);free(text);return fail("input is not valid UTF-8 text");}
    free(input);
    /* Reserve original stdout solely for WAV, including during engine startup. */
    int output_fd=dup(STDOUT_FILENO);
    if(output_fd<0||dup2(STDERR_FILENO,STDOUT_FILENO)<0){free(text);if(output_fd>=0)close(output_fd);return fail("output unavailable");}
    FILE *output=fdopen(output_fd,"wb");
    if(!output){close(output_fd);free(text);return fail("output unavailable");}
    int result=TextToSpeechInit(receive_audio,NULL);
    // Init schedules its default voice asynchronously. SetRate drains that
    // pending change through the phoneme pipeline before selecting our person.
    if(!result)TextToSpeechSetRate(rate);
    if(!result)result=TextToSpeechChangeVoice(voice->native);
    if(!result)result=TextToSpeechStart(text,NULL,WAVE_FORMAT_1M16);
    if(!result)result=TextToSpeechSync();
    free(text);
    if(result||audio_failed){free(audio);fclose(output);return fail("synthesis failed or exceeded 16 MiB PCM limit");}
    unsigned char header[44]={
        'R','I','F','F',0,0,0,0,'W','A','V','E','f','m','t',' ',16,0,0,0,
        1,0,1,0,0,0,0,0,0,0,0,0,2,0,16,0,'d','a','t','a',0,0,0,0};
    le32(header+4,(uint32_t)audio_size+36);le32(header+24,11025);le32(header+28,22050);le32(header+40,(uint32_t)audio_size);
    int good=fwrite(header,1,sizeof header,output)==sizeof header&&fwrite(audio,1,audio_size,output)==audio_size;
    if(fclose(output))good=0;
    free(audio);return good?0:fail("could not write WAV output");
}
